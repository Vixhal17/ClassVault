import asyncio
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
import redis.asyncio as aioredis
from unittest.mock import patch

import pymupdf

from app.main import app
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.core.database import AsyncSessionLocal
from app.models.user import User, UserRole
from app.models.course import Course
from app.models.unit import Unit
from app.models.file import File, FileStatus
from app.worker.worker import process_pdf

settings = get_settings()


def create_course_pdf(title: str, text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), f"{title}\n\n{text}")
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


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


@pytest.mark.asyncio
async def test_global_ip_121st_request_gets_429(clean_redis):
    """Verify that from a single IP, the 121st request in a minute returns 429 with Retry-After and X-RateLimit-* headers."""
    transport = ASGITransport(app=app)
    ip = f"198.51.100.{uuid.uuid4().int % 200 + 1}"
    student = await create_user("Global Student", UserRole.STUDENT)
    token = create_access_token(student.id, student.role.value)
    headers = {"Authorization": f"Bearer {token}", "x-forwarded-for": ip}

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Send 120 requests sequentially or in chunks
        for _ in range(120):
            res = await client.get("/courses", headers=headers)
            assert res.status_code == 200
            assert res.headers["x-ratelimit-limit"] == "120"

        # 121st request must trigger 429 Too Many Requests
        res_blocked = await client.get("/courses", headers=headers)
        assert res_blocked.status_code == 429, f"Expected 429 on 121st request, got {res_blocked.status_code}"
        assert "Rate limit exceeded" in res_blocked.json()["detail"]
        assert "retry-after" in res_blocked.headers
        assert res_blocked.headers["x-ratelimit-limit"] == "120"
        assert res_blocked.headers["x-ratelimit-remaining"] == "0"
        assert "x-ratelimit-reset" in res_blocked.headers


@pytest.mark.asyncio
async def test_different_ips_are_independent(clean_redis):
    """Verify that rate limits are tracked independently per IP address."""
    transport = ASGITransport(app=app)
    rand_prefix = uuid.uuid4().hex[:6]
    ip_a = f"198.51.{uuid.uuid4().int % 200 + 1}.10"
    ip_b = f"198.51.{uuid.uuid4().int % 200 + 1}.20"
    student = await create_user(f"Independent Student {rand_prefix}", UserRole.STUDENT)
    token = create_access_token(student.id, student.role.value)

    headers_a = {"Authorization": f"Bearer {token}", "x-forwarded-for": ip_a}
    headers_b = {"Authorization": f"Bearer {token}", "x-forwarded-for": ip_b}

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Exhaust limit for IP A (120 requests)
        for _ in range(120):
            res = await client.get("/courses", headers=headers_a)
            assert res.status_code == 200

        # IP A is blocked on 121st request
        res_a = await client.get("/courses", headers=headers_a)
        assert res_a.status_code == 429

        # IP B has a separate quota and must succeed
        res_b = await client.get("/courses", headers=headers_b)
        assert res_b.status_code == 200
        assert res_b.headers["x-ratelimit-limit"] == "120"
        assert int(res_b.headers["x-ratelimit-remaining"]) == 119


@pytest.mark.asyncio
async def test_21st_chat_query_by_same_user_gets_429(clean_redis):
    """Verify that the 21st chat query in an hour by the same user gets 429 with headers."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        teacher = await create_user("Prof ChatLimit", UserRole.TEACHER)
        student1 = await create_user("Student One", UserRole.STUDENT)
        student2 = await create_user("Student Two", UserRole.STUDENT)

        t_token = create_access_token(teacher.id, teacher.role.value)
        s1_token = create_access_token(student1.id, student1.role.value)
        s2_token = create_access_token(student2.id, student2.role.value)

        test_ip = f"198.51.{uuid.uuid4().int % 200 + 1}.50"
        t_headers = {"Authorization": f"Bearer {t_token}", "x-forwarded-for": test_ip}
        s1_headers = {"Authorization": f"Bearer {s1_token}", "x-forwarded-for": test_ip}
        s2_headers = {"Authorization": f"Bearer {s2_token}", "x-forwarded-for": test_ip}

        # Create course & enroll students
        c_res = await client.post("/courses", headers=t_headers, json={"name": "Rate Limit Chat", "code": "RL101"})
        course_id = c_res.json()["id"]
        join_code = c_res.json()["join_code"]

        u_res = await client.post(f"/courses/{course_id}/units", headers=t_headers, json={"title": "Unit 1", "position": 0})
        unit_id = u_res.json()["id"]

        j1 = await client.post("/courses/join", headers=s1_headers, json={"code": join_code})
        await client.patch(f"/enrollments/{j1.json()['id']}", headers=t_headers, json={"status": "approved"})

        j2 = await client.post("/courses/join", headers=s2_headers, json={"code": join_code})
        await client.patch(f"/enrollments/{j2.json()['id']}", headers=t_headers, json={"status": "approved"})

        # Upload a small PDF
        pdf_bytes = create_course_pdf("Rate Limit Doc", "RAG chat is rate limited to 20 queries per hour per user.")
        upload_res = await client.post(
            f"/units/{unit_id}/files",
            headers=t_headers,
            files={"file": ("doc.pdf", pdf_bytes, "application/pdf")},
        )
        await process_pdf({"job_try": 1, "redis": None}, upload_res.json()["file_id"])

        # Student 1 sends 20 queries (all succeed)
        for i in range(20):
            res = await client.post(
                f"/courses/{course_id}/chat",
                headers=s1_headers,
                json={"question": f"Question {i}?"},
            )
            assert res.status_code == 200

        # Student 1's 21st query must receive 429
        res_blocked = await client.post(
            f"/courses/{course_id}/chat",
            headers=s1_headers,
            json={"question": "Question 21?"},
        )
        assert res_blocked.status_code == 429
        assert "Rate limit exceeded" in res_blocked.json()["detail"]
        assert "retry-after" in res_blocked.headers
        assert res_blocked.headers["x-ratelimit-limit"] == "20"
        assert res_blocked.headers["x-ratelimit-remaining"] == "0"
        assert "x-ratelimit-reset" in res_blocked.headers

        # Student 2 (different user) has their own separate quota and succeeds
        res_s2 = await client.post(
            f"/courses/{course_id}/chat",
            headers=s2_headers,
            json={"question": "Student 2 question?"},
        )
        assert res_s2.status_code == 200


@pytest.mark.asyncio
async def test_redis_down_fails_open_with_documented_behavior():
    """Verify fail-open policy: when Redis is down, requests proceed without 500 errors."""
    transport = ASGITransport(app=app)
    ip = "198.51.100.99"
    student = await create_user("FailOpen Student", UserRole.STUDENT)
    token = create_access_token(student.id, student.role.value)
    headers = {"Authorization": f"Bearer {token}", "x-forwarded-for": ip}

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch("app.main.get_redis_client", side_effect=aioredis.ConnectionError("Redis connection refused")):
            res = await client.get("/courses", headers=headers)
            assert res.status_code == 200
