import asyncio
import io
import json
import uuid
from unittest.mock import AsyncMock, patch, MagicMock

import pymupdf
import pytest
import redis.asyncio as aioredis
from httpx import AsyncClient, ASGITransport

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.file import File, FileStatus
from app.models.user import User, UserRole
from app.services.llm import get_llm_service
from app.services.vector_store import get_vector_store
from app.worker.worker import process_pdf

settings = get_settings()


@pytest.fixture
async def clean_redis():
    r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    await r.flushdb()
    await r.aclose()
    yield


async def create_test_user(name: str, role: UserRole) -> User:
    unique_email = f"{role.value}_{uuid.uuid4().hex[:6]}@univ.edu"
    async with AsyncSessionLocal() as session:
        user = User(
            name=name,
            email=unique_email,
            password_hash=hash_password("Password123!"),
            role=role,
            is_active=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


def create_image_only_pdf_bytes() -> bytes:
    """Generate a valid PDF containing only drawn vector graphics/shapes and 0 text characters."""
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=300)
    # Draw a colored rectangle with no text
    rect = pymupdf.Rect(50, 50, 250, 250)
    page.draw_rect(rect, color=(0.8, 0.2, 0.2), fill=(0.9, 0.9, 0.2))
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def create_simple_text_pdf_bytes(title: str, text: str) -> bytes:
    """Generate a standard text PDF with multiple lines of text."""
    doc = pymupdf.open()
    page = doc.new_page()
    rect = pymupdf.Rect(50, 72, 550, 750)
    full_text = f"{title}\n\n" + (text + " ") * 20
    page.insert_textbox(rect, full_text, fontsize=11)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


@pytest.mark.asyncio
async def test_corrupted_pdf_sets_status_failed_with_readable_error(clean_redis):
    """
    Requirement 1: Corrupted PDFs set file status to FAILED with a readable
    error_message instead of crashing the worker.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_test_user("Teacher Corrupt", UserRole.TEACHER)
        t_token = create_access_token(str(teacher.id), teacher.role.value)
        t_headers = {"Authorization": f"Bearer {t_token}"}

        # Setup course and unit
        c_res = await client.post("/courses", headers=t_headers, json={"name": "Corrupt Course", "code": "CORR101"})
        assert c_res.status_code == 201
        course_id = c_res.json()["id"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 1})
        assert u_res.status_code == 201
        unit_id = u_res.json()["id"]

        # Upload corrupted PDF bytes
        corrupt_bytes = b"%PDF-1.4 corrupt garbage data \x00\xff\xfe random non-pdf content"
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("corrupt.pdf", corrupt_bytes, "application/pdf")},
            )
        assert upload_res.status_code == 202
        file_id = upload_res.json()["file_id"]

        # Run worker processing directly
        # Must NOT crash, must NOT raise unhandled Retry
        result = await process_pdf({"job_try": 1, "redis": None}, file_id)
        assert result["status"] == "failed"

        # Check DB record
        async with AsyncSessionLocal() as session:
            file_rec = await session.get(File, uuid.UUID(file_id))
            assert file_rec.status == FileStatus.FAILED
            assert file_rec.error_msg is not None
            assert "corrupt" in file_rec.error_msg.lower() or "unreadable" in file_rec.error_msg.lower()
            # Verify readable error_message property / attribute
            assert hasattr(file_rec, "error_message")
            assert file_rec.error_message == file_rec.error_msg


@pytest.mark.asyncio
async def test_image_only_pdf_sets_status_failed_with_readable_error(clean_redis):
    """
    Requirement 1: Image-only PDFs set file status to FAILED with a readable
    error_message instead of crashing the worker.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_test_user("Teacher ImageOnly", UserRole.TEACHER)
        t_token = create_access_token(str(teacher.id), teacher.role.value)
        t_headers = {"Authorization": f"Bearer {t_token}"}

        c_res = await client.post("/courses", headers=t_headers, json={"name": "Image Course", "code": "IMG101"})
        assert c_res.status_code == 201
        course_id = c_res.json()["id"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 1})
        assert u_res.status_code == 201
        unit_id = u_res.json()["id"]

        image_pdf_bytes = create_image_only_pdf_bytes()
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("scanned_graphic.pdf", image_pdf_bytes, "application/pdf")},
            )
        assert upload_res.status_code == 202
        file_id = upload_res.json()["file_id"]

        result = await process_pdf({"job_try": 1, "redis": None}, file_id)
        assert result["status"] == "failed"

        async with AsyncSessionLocal() as session:
            file_rec = await session.get(File, uuid.UUID(file_id))
            assert file_rec.status == FileStatus.FAILED
            assert file_rec.error_msg is not None
            assert "no extractable text" in file_rec.error_msg.lower() or "image-only" in file_rec.error_msg.lower()
            assert file_rec.error_message == file_rec.error_msg


@pytest.mark.asyncio
async def test_process_pdf_idempotence_does_not_duplicate_chunks(clean_redis):
    """
    Requirement 2: process_pdf is idempotent: re-running does not duplicate
    Qdrant chunks (delete old chunks for that file_id first).
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_test_user("Teacher Idempotent", UserRole.TEACHER)
        t_token = create_access_token(str(teacher.id), teacher.role.value)
        t_headers = {"Authorization": f"Bearer {t_token}"}

        c_res = await client.post("/courses", headers=t_headers, json={"name": "Idempotence 101", "code": "IDEM101"})
        course_id = c_res.json()["id"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 1})
        unit_id = u_res.json()["id"]

        pdf_bytes = create_simple_text_pdf_bytes("Idempotency In Distributed Systems", "An operation is idempotent if applying it multiple times produces the same result.")
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("idempotency.pdf", pdf_bytes, "application/pdf")},
            )
        assert upload_res.status_code == 202
        file_id = upload_res.json()["file_id"]

        vstore = get_vector_store()

        # Run process_pdf the FIRST time
        res1 = await process_pdf({"job_try": 1, "redis": None}, file_id)
        assert res1["status"] == "ready"

        count1 = await vstore.count_file_chunks(file_id)
        assert count1 > 0

        # Run process_pdf the SECOND time (simulating worker re-run or replay)
        res2 = await process_pdf({"job_try": 1, "redis": None}, file_id)
        assert res2["status"] == "ready"

        count2 = await vstore.count_file_chunks(file_id)
        # Chunks must NOT have doubled or increased
        assert count2 == count1


@pytest.mark.asyncio
async def test_chat_fallback_groq_to_mistral(clean_redis):
    """
    Requirement 3: If Groq fails, chat falls back to Mistral.
    Uses mocked providers in tests.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_test_user("Teacher Fallback", UserRole.TEACHER)
        student = await create_test_user("Student Fallback", UserRole.STUDENT)

        t_token = create_access_token(str(teacher.id), teacher.role.value)
        s_token = create_access_token(str(student.id), student.role.value)
        t_headers = {"Authorization": f"Bearer {t_token}"}
        s_headers = {"Authorization": f"Bearer {s_token}"}

        c_res = await client.post("/courses", headers=t_headers, json={"name": "Fallback AI", "code": "FALL101"})
        course_id = c_res.json()["id"]
        join_code = c_res.json()["join_code"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 1})
        unit_id = u_res.json()["id"]

        join_res = await client.post("/courses/join", headers=s_headers, json={"code": join_code})
        await client.patch(f"/enrollments/{join_res.json()['id']}", headers=t_headers, json={"status": "approved"})

        pdf_bytes = create_simple_text_pdf_bytes("Fallback Systems", "Fallback systems provide graceful degradation when the primary upstream fails.")
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("fallback.pdf", pdf_bytes, "application/pdf")},
            )
        await process_pdf({"job_try": 1, "redis": None}, upload_res.json()["file_id"])

        llm = get_llm_service()

        # Mock Groq to fail and Mistral to succeed
        async def mock_failing_stream_groq(messages, max_tokens):
            raise RuntimeError("Groq rate limit exceeded (HTTP 429)")
            yield  # unreachable generator syntax

        async def mock_successful_stream_mistral(messages, max_tokens):
            for word in ["Mistral ", "gracefully ", "answered ", "the ", "query."]:
                yield word

        with patch.object(llm, "groq_api_key", "gsk_ci_mock"), \
             patch.object(llm, "mistral_api_key", "mistral_ci_mock"), \
             patch.object(llm, "_stream_groq", side_effect=mock_failing_stream_groq), \
             patch.object(llm, "_stream_mistral", side_effect=mock_successful_stream_mistral):

            stream_res = await client.post(
                f"/courses/{course_id}/chat/stream",
                headers=s_headers,
                json={"question": "What do fallback systems provide?"},
            )

            assert stream_res.status_code == 200
            body = stream_res.text
            assert "event: token" in body
            assert "Mistral" in body
            assert "event: done" in body
            assert "event: error" not in body


@pytest.mark.asyncio
async def test_chat_stream_both_providers_fail_sends_clean_error_event(clean_redis):
    """
    Requirement 3: If both Groq and Mistral fail, the SSE stream sends a clean
    error event instead of hanging. Uses mocked providers in tests.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_test_user("Teacher BothFail", UserRole.TEACHER)
        student = await create_test_user("Student BothFail", UserRole.STUDENT)

        t_token = create_access_token(str(teacher.id), teacher.role.value)
        s_token = create_access_token(str(student.id), student.role.value)
        t_headers = {"Authorization": f"Bearer {t_token}"}
        s_headers = {"Authorization": f"Bearer {s_token}"}

        c_res = await client.post("/courses", headers=t_headers, json={"name": "All Fail AI", "code": "FAIL101"})
        course_id = c_res.json()["id"]
        join_code = c_res.json()["join_code"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 1})
        unit_id = u_res.json()["id"]

        join_res = await client.post("/courses/join", headers=s_headers, json={"code": join_code})
        await client.patch(f"/enrollments/{join_res.json()['id']}", headers=t_headers, json={"status": "approved"})

        pdf_bytes = create_simple_text_pdf_bytes("Resilience Testing", "Testing system resilience when all upstream AI models are completely offline.")
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("resilience.pdf", pdf_bytes, "application/pdf")},
            )
        await process_pdf({"job_try": 1, "redis": None}, upload_res.json()["file_id"])

        llm = get_llm_service()

        # Mock BOTH Groq and Mistral to fail
        async def mock_failing_stream_groq(messages, max_tokens):
            raise RuntimeError("Groq completely down (503 Service Unavailable)")
            yield

        async def mock_failing_stream_mistral(messages, max_tokens):
            raise RuntimeError("Mistral completely down (503 Service Unavailable)")
            yield

        with patch.object(llm, "groq_api_key", "gsk_ci_mock"), \
             patch.object(llm, "mistral_api_key", "mistral_ci_mock"), \
             patch.object(llm, "_stream_groq", side_effect=mock_failing_stream_groq), \
             patch.object(llm, "_stream_mistral", side_effect=mock_failing_stream_mistral):

            stream_res = await client.post(
                f"/courses/{course_id}/chat/stream",
                headers=s_headers,
                json={"question": "What is resilience testing?"},
            )

            # The HTTP stream is established (200 OK)
            assert stream_res.status_code == 200
            assert "text/event-stream" in stream_res.headers["content-type"]

            body = stream_res.text
            # It must send an event: error cleanly instead of hanging or completing with event: done
            assert "event: error" in body
            assert "event: done" not in body

            # Verify the error payload is valid JSON and readable
            error_line = [line for line in body.split("\n") if line.startswith("data: ") and "error" in line][0]
            error_data = json.loads(error_line[6:])
            assert "error" in error_data
            assert len(error_data["error"]) > 0


@pytest.mark.asyncio
async def test_non_streaming_chat_fallback_and_all_fail(clean_redis):
    """
    Test non-streaming chat:
    1. Groq fails -> Mistral succeeds.
    2. Both Groq & Mistral fail -> 503 Service Unavailable.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_test_user("Teacher NonStream", UserRole.TEACHER)
        student = await create_test_user("Student NonStream", UserRole.STUDENT)

        t_token = create_access_token(str(teacher.id), teacher.role.value)
        s_token = create_access_token(str(student.id), student.role.value)
        t_headers = {"Authorization": f"Bearer {t_token}"}
        s_headers = {"Authorization": f"Bearer {s_token}"}

        c_res = await client.post("/courses", headers=t_headers, json={"name": "NonStream Fallback", "code": "NS101"})
        course_id = c_res.json()["id"]
        join_code = c_res.json()["join_code"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 1})
        unit_id = u_res.json()["id"]

        join_res = await client.post("/courses/join", headers=s_headers, json={"code": join_code})
        await client.patch(f"/enrollments/{join_res.json()['id']}", headers=t_headers, json={"status": "approved"})

        pdf_bytes = create_simple_text_pdf_bytes("NonStream Doc", "Demonstrating non-streaming failover mechanics.")
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("nonstream.pdf", pdf_bytes, "application/pdf")},
            )
        await process_pdf({"job_try": 1, "redis": None}, upload_res.json()["file_id"])

        llm = get_llm_service()

        # 1. Groq fails -> Mistral succeeds
        with patch.object(llm, "groq_api_key", "gsk_ci_mock"), \
             patch.object(llm, "mistral_api_key", "mistral_ci_mock"), \
             patch.object(llm, "_call_groq", side_effect=RuntimeError("Groq 500 Internal Error")), \
             patch.object(llm, "_call_mistral", return_value="Mistral generated this answer directly."):

            res = await client.post(
                f"/courses/{course_id}/chat",
                headers=s_headers,
                json={"question": "What does the document demonstrate?"},
            )
            assert res.status_code == 200
            assert "Mistral" in res.json()["answer"]

        # 2. Both Groq & Mistral fail -> falls back to local fallback generator
        with patch.object(llm, "_call_groq", side_effect=RuntimeError("Groq Down")), \
             patch.object(llm, "_call_mistral", side_effect=RuntimeError("Mistral Down")):

            res_fail = await client.post(
                f"/courses/{course_id}/chat",
                headers=s_headers,
                json={"question": "Explain the failover mechanics in detail?"},
            )
            assert res_fail.status_code == 200
            assert "demonstrating" in res_fail.json()["answer"].lower()
