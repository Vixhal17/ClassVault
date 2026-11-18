import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, AsyncMock
import pytest
from httpx import AsyncClient, ASGITransport
import pymupdf
import redis.asyncio as aioredis
from sqlalchemy import select

from app.main import app
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.security import create_access_token, hash_password
from app.models.user import User, UserRole
from app.models.course import Course
from app.models.unit import Unit
from app.models.file import File, FileStatus
from app.worker.worker import process_pdf, purge_old_deleted_files
from app.services.vector_store import get_vector_store, DocumentChunk

settings = get_settings()


@pytest.fixture
async def clean_redis():
    r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    await r.flushdb()
    await r.aclose()
    yield


async def create_user(name: str, role: UserRole) -> User:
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


def create_pdf(title: str, body: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), f"{title}\n\n{body}")
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.mark.asyncio
async def test_course_version_bumped_on_all_lifecycle_events(clean_redis):
    """
    Verify course_version is bumped on all four lifecycle events:
    1. File re-processing (retry)
    2. Soft-delete
    3. Restore
    4. Permanent purge
    """
    r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    teacher = await create_user("Prof Lifecycle", UserRole.TEACHER)
    token = create_access_token(teacher.id, teacher.role)
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncSessionLocal() as session:
        course = Course(
            name="Lifecycle 101",
            code=f"LC_{uuid.uuid4().hex[:4]}",
            teacher_id=teacher.id,
            join_code=f"C{uuid.uuid4().hex[:5].upper()}",
        )
        session.add(course)
        await session.flush()
        unit = Unit(course_id=course.id, title="Unit 1", position=0)
        session.add(unit)
        await session.flush()
        file_rec = File(
            course_id=course.id,
            unit_id=unit.id,
            original_name="lifecycle.pdf",
            storage_key=f"courses/{course.id}/units/{unit.id}/lifecycle.pdf",
            size_bytes=1024,
            sha256="abc123456",
            page_count=1,
            status=FileStatus.FAILED,
            error_msg="Temporary failure",
        )
        session.add(file_rec)
        await session.commit()
        course_id = course.id
        file_id = file_rec.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Set initial course version to 10
        await r.set(f"course_version:{course_id}", 10)

        # 1. File re-processing / retry -> bumps course_version to 11
        retry_res = await client.post(f"/files/{file_id}/retry", headers=headers)
        assert retry_res.status_code == 200
        v1 = await r.get(f"course_version:{course_id}")
        assert v1 == "11", f"Expected version 11 after retry, got {v1}"

        # 2. Soft-delete -> bumps course_version to 12
        del_res = await client.delete(f"/files/{file_id}", headers=headers)
        assert del_res.status_code == 200
        v2 = await r.get(f"course_version:{course_id}")
        assert v2 == "12", f"Expected version 12 after soft-delete, got {v2}"

        # 3. Restore -> bumps course_version to 13
        restore_res = await client.post(f"/files/{file_id}/restore", headers=headers)
        assert restore_res.status_code == 200
        v3 = await r.get(f"course_version:{course_id}")
        assert v3 == "13", f"Expected version 13 after restore, got {v3}"

        # 4. Permanent purge -> bumps course_version to 14
        # Mark file as soft-deleted 31 days ago
        async with AsyncSessionLocal() as session:
            stmt = select(File).where(File.id == file_id)
            res = await session.execute(stmt)
            f_db = res.scalar_one()
            f_db.deleted_at = datetime.now(timezone.utc) - timedelta(days=31)
            await session.commit()

        # Run purge cron job
        ctx = {"redis": r}
        await purge_old_deleted_files(ctx)

        v4 = await r.get(f"course_version:{course_id}")
        assert v4 == "14", f"Expected version 14 after permanent purge, got {v4}"

    await r.aclose()


@pytest.mark.asyncio
async def test_qdrant_search_excludes_soft_deleted_and_reincludes_restored():
    """
    Confirm chunks from a soft-deleted file are excluded from Qdrant search,
    and that restoring/re-indexing re-includes them.
    """
    vstore = get_vector_store()
    c_id = str(uuid.uuid4())
    u_id = str(uuid.uuid4())
    f_id = str(uuid.uuid4())

    chunk = DocumentChunk(
        chunk_index=0,
        text="Heisenberg uncertainty principle states precise position and momentum cannot be known simultaneously.",
        page=1,
        file_id=f_id,
        file_name="quantum.pdf",
        unit_id=u_id,
        course_id=c_id,
    )

    # 1. Upsert chunks
    upserted = await vstore.upsert_chunks(
        course_id=c_id,
        unit_id=u_id,
        file_id=f_id,
        file_name="quantum.pdf",
        chunks=[chunk],
    )
    assert upserted >= 1

    # Search finds it
    results = await vstore.search(course_id=c_id, query="Heisenberg uncertainty principle")
    assert any(r.file_id == f_id for r in results)

    # 2. Soft-delete -> delete_file_chunks removes from Qdrant
    await vstore.delete_file_chunks(f_id)

    # Search excludes it
    results_after_del = await vstore.search(course_id=c_id, query="Heisenberg uncertainty principle")
    assert not any(r.file_id == f_id for r in results_after_del)

    # 3. Restore / re-index -> upsert_chunks re-includes it
    await vstore.upsert_chunks(
        course_id=c_id,
        unit_id=u_id,
        file_id=f_id,
        file_name="quantum.pdf",
        chunks=[chunk],
    )

    # Search finds it again
    results_after_restore = await vstore.search(course_id=c_id, query="Heisenberg uncertainty principle")
    assert any(r.file_id == f_id for r in results_after_restore)


@pytest.mark.asyncio
async def test_rag_cache_end_to_end_delete_and_restore(clean_redis):
    """
    End-to-end test:
    - Upload file with distinctive content
    - Ingest and ask question -> answered with citation
    - Soft-delete file -> ask again -> must NOT return stale cached answer or citations
    - Restore file and re-ingest -> ask again -> available again with citation
    """
    r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_user("Prof E2E", UserRole.TEACHER)
        student = await create_user("Student E2E", UserRole.STUDENT)

        t_token = create_access_token(teacher.id, teacher.role)
        s_token = create_access_token(student.id, student.role)
        t_headers = {"Authorization": f"Bearer {t_token}"}
        s_headers = {"Authorization": f"Bearer {s_token}"}

        # Create course & unit
        c_res = await client.post("/courses", headers=t_headers, json={"name": "Quantum Mechanics", "code": "PHYS301"})
        course_id = c_res.json()["id"]
        join_code = c_res.json()["join_code"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Entanglement", "position": 1})
        unit_id = u_res.json()["id"]

        # Student joins
        join_res = await client.post("/courses/join", headers=s_headers, json={"code": join_code})
        await client.patch(f"/enrollments/{join_res.json()['id']}", headers=t_headers, json={"status": "approved"})

        # Upload distinctive PDF
        pdf_bytes = create_pdf(
            "Quantum Entanglement Basics",
            "Bell state measurements allow quantum teleportation between entangled qubit pairs."
        )
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            upload_res = await client.post(
                f"/units/{unit_id}/files",
                headers=t_headers,
                files={"file": ("quantum-teleport.pdf", pdf_bytes, "application/pdf")},
            )
        file_id = upload_res.json()["file_id"]

        # Process PDF
        ctx = {"job_try": 1, "redis": r}
        worker_res = await process_pdf(ctx, file_id)
        assert worker_res["status"] == "ready"

        # 1. Ask question -> answered from material
        q = "How do Bell state measurements relate to quantum teleportation?"
        res1 = await client.post(f"/courses/{course_id}/chat", headers=s_headers, json={"question": q})
        assert res1.status_code == 200
        data1 = res1.json()
        assert "teleportation" in data1["answer"].lower() or "bell" in data1["answer"].lower()
        assert len(data1["sources"]) >= 1
        assert data1["sources"][0]["file_name"] == "quantum-teleport.pdf"

        # 2. Identical question hits cache
        res2 = await client.post(f"/courses/{course_id}/chat", headers=s_headers, json={"question": q})
        assert res2.status_code == 200
        assert res2.json()["answer"] == data1["answer"]

        # 3. Soft-delete the file
        del_res = await client.delete(f"/files/{file_id}", headers=t_headers)
        assert del_res.status_code == 200

        # 4. Ask identical question again -> cache must be invalidated, no citations, unanswerable
        res3 = await client.post(f"/courses/{course_id}/chat", headers=s_headers, json={"question": q})
        assert res3.status_code == 200
        data3 = res3.json()
        assert "couldn't find" in data3["answer"].lower() or "no relevant" in data3["answer"].lower()
        assert len(data3["sources"]) == 0

        # 5. Restore the file
        with patch("app.api.files.get_arq_pool", new_callable=AsyncMock):
            restore_res = await client.post(f"/files/{file_id}/restore", headers=t_headers)
        assert restore_res.status_code == 200

        # Re-process file
        worker_res2 = await process_pdf(ctx, file_id)
        assert worker_res2["status"] == "ready"

        # 6. Ask identical question again -> answered again with citation
        res4 = await client.post(f"/courses/{course_id}/chat", headers=s_headers, json={"question": q})
        assert res4.status_code == 200
        data4 = res4.json()
        assert "teleportation" in data4["answer"].lower() or "bell" in data4["answer"].lower()
        assert len(data4["sources"]) >= 1
        assert data4["sources"][0]["file_name"] == "quantum-teleport.pdf"

    await r.aclose()
