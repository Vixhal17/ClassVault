import pytest
from unittest.mock import patch
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_health_check_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["services"]["postgres"] == "healthy"
        assert data["services"]["redis"] == "healthy"
        assert data["services"]["qdrant"] == "healthy"
        assert "storage" in data["services"]


@pytest.mark.asyncio
async def test_health_live_endpoint():
    """Liveness probe: immediate 200 OK with no dependency calls."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health/live")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "alive"


@pytest.mark.asyncio
async def test_health_ready_success():
    """Readiness probe: 200 OK when all dependencies are healthy."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health/ready")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"
        assert data["services"]["postgres"] == "healthy"
        assert data["services"]["redis"] == "healthy"
        assert data["services"]["qdrant"] == "healthy"


@pytest.mark.asyncio
async def test_health_ready_failure_when_dependency_down():
    """Readiness probe: 503 Service Unavailable when any dependency is down."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        with patch("app.api.health.check_postgres", return_value=(False, "unhealthy: connection refused")):
            response = await ac.get("/health/ready")
            assert response.status_code == 503
            data = response.json()
            assert data["status"] == "unhealthy"
            assert "unhealthy" in data["services"]["postgres"]
