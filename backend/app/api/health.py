import asyncio
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from qdrant_client import AsyncQdrantClient

from app.core.config import get_settings
from app.core.database import engine
from app.core.rate_limit import get_redis_client
from app.services.vector_store import get_vector_store
from app.services.storage import storage
from app.core.logging import logger

router = APIRouter(tags=["System"])
settings = get_settings()

DEFAULT_TIMEOUT = 2.0  # seconds timeout per dependency check


async def check_postgres() -> tuple[bool, str]:
    """Check PostgreSQL connectivity with short timeout."""
    try:
        async with asyncio.timeout(DEFAULT_TIMEOUT):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True, "healthy"
    except Exception as e:
        logger.error(f"PostgreSQL health check failed: {e}")
        return False, f"unhealthy: {e}"


async def check_redis() -> tuple[bool, str]:
    """Check Redis connectivity using pooled client with short timeout."""
    try:
        async with asyncio.timeout(DEFAULT_TIMEOUT):
            r = await get_redis_client()
            pong = await r.ping()
            await r.aclose()
            if pong:
                return True, "healthy"
            return False, "unhealthy: no pong"
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        return False, f"unhealthy: {e}"


async def check_qdrant() -> tuple[bool, str]:
    """Check Qdrant connectivity reusing vector store client with short timeout."""
    try:
        async with asyncio.timeout(DEFAULT_TIMEOUT):
            vstore = get_vector_store()
            client = getattr(vstore, "client", None)
            if client is not None:
                await client.get_collections()
            else:
                qc = AsyncQdrantClient(url=settings.QDRANT_URL, check_compatibility=False)
                await qc.get_collections()
                await qc.close()
            return True, "healthy"
    except Exception as e:
        logger.error(f"Qdrant health check failed: {e}")
        return False, f"unhealthy: {e}"


async def check_storage() -> tuple[bool, str]:
    """Check Cloudflare R2 / S3 storage connectivity."""
    if not storage.is_configured:
        return True, "placeholder (credentials pending)"
    try:
        async with asyncio.timeout(DEFAULT_TIMEOUT):
            storage_ok = await storage.ping()
            return (True if storage_ok else False, "healthy" if storage_ok else "unhealthy")
    except Exception as e:
        logger.error(f"Storage health check failed: {e}")
        return False, f"unhealthy: {e}"


@router.get("/health/live")
async def liveness_check():
    """Liveness probe: returns immediate 200 OK without any dependency calls."""
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "alive"}
    )


@router.get("/health/ready")
async def readiness_check():
    """
    Readiness probe: runs concurrent dependency checks with short timeouts.
    Returns 503 if any required dependency is down or unhealthy.
    """
    pg_res, redis_res, qdrant_res, storage_res = await asyncio.gather(
        check_postgres(),
        check_redis(),
        check_qdrant(),
        check_storage(),
        return_exceptions=True,
    )

    def parse_res(res, name):
        if isinstance(res, Exception):
            logger.error(f"{name} check crashed: {res}")
            return False, f"unhealthy: {res}"
        return res

    pg_ok, pg_status = parse_res(pg_res, "Postgres")
    redis_ok, redis_status = parse_res(redis_res, "Redis")
    qdrant_ok, qdrant_status = parse_res(qdrant_res, "Qdrant")
    storage_ok, storage_status = parse_res(storage_res, "Storage")

    details = {
        "postgres": pg_status,
        "redis": redis_status,
        "qdrant": qdrant_status,
        "storage": storage_status,
    }

    is_ready = pg_ok and redis_ok and qdrant_ok and storage_ok
    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if is_ready else "unhealthy",
            "services": details,
        }
    )


@router.get("/health")
async def legacy_health_check():
    """Consolidated health check running concurrent dependency checks."""
    pg_res, redis_res, qdrant_res, storage_res = await asyncio.gather(
        check_postgres(),
        check_redis(),
        check_qdrant(),
        check_storage(),
        return_exceptions=True,
    )

    def parse_res(res, name):
        if isinstance(res, Exception):
            return False, f"unhealthy: {res}"
        return res

    pg_ok, pg_status = parse_res(pg_res, "Postgres")
    redis_ok, redis_status = parse_res(redis_res, "Redis")
    qdrant_ok, qdrant_status = parse_res(qdrant_res, "Qdrant")
    storage_ok, storage_status = parse_res(storage_res, "Storage")

    details = {
        "postgres": pg_status,
        "redis": redis_status,
        "qdrant": qdrant_status,
        "storage": storage_status,
    }

    is_healthy = pg_ok and redis_ok and qdrant_ok and storage_ok
    status_code = status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content={
            "status": "healthy" if is_healthy else "degraded",
            "services": details,
        }
    )
