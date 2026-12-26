import asyncio
import time
import uuid
from typing import AsyncGenerator, Optional
from fastapi import Request, HTTPException, status
import redis.asyncio as aioredis

from app.core.config import get_settings

settings = get_settings()

_redis_pool: Optional[aioredis.ConnectionPool] = None
_redis_loop: Optional[asyncio.AbstractEventLoop] = None


def get_redis_pool() -> aioredis.ConnectionPool:
    global _redis_pool, _redis_loop
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if _redis_pool is None or _redis_loop != current_loop or (_redis_loop and _redis_loop.is_closed()):
        _redis_pool = aioredis.ConnectionPool.from_url(settings.REDIS_URL, decode_responses=True)
        _redis_loop = current_loop
    return _redis_pool


async def get_redis_client() -> aioredis.Redis:
    return aioredis.Redis(connection_pool=get_redis_pool())


async def close_redis_pool():
    global _redis_pool, _redis_loop
    if _redis_pool:
        try:
            await _redis_pool.disconnect()
        except Exception:
            pass
        _redis_pool = None
        _redis_loop = None


async def get_redis() -> AsyncGenerator[aioredis.Redis, None]:
    client = await get_redis_client()
    try:
        yield client
    finally:
        await client.aclose()


def get_client_ip(request: Request) -> str:
    """Extract client IP, handling proxies safely."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
local expire_ttl = tonumber(ARGV[5])

redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)

if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local oldest_score = now
    if #oldest >= 2 then
        oldest_score = tonumber(oldest[2])
    end
    return {0, count, tostring(oldest_score)}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, expire_ttl)
return {1, count + 1, '0'}
"""


async def check_sliding_window_rate_limit(
    redis: aioredis.Redis,
    key_prefix: str,
    identifier: str,
    limit: int,
    window_seconds: int,
) -> dict:
    """
    Atomic sliding window rate limit implementation using a Redis Lua script over a ZSET.
    Raises HTTPException(429) with standard rate limit headers when exceeded:
    - Retry-After
    - X-RateLimit-Limit
    - X-RateLimit-Remaining
    - X-RateLimit-Reset
    Returns rate limit metrics dict: {"limit": limit, "remaining": remaining, "reset": reset}
    """
    now = time.time()
    key = f"ratelimit:{key_prefix}:{identifier}"
    member = f"{now}:{uuid.uuid4().hex[:8]}"

    result = await redis.eval(
        _SLIDING_WINDOW_LUA,
        1,
        key,
        str(now),
        str(window_seconds),
        str(limit),
        member,
        str(window_seconds + 5),
    )
    allowed = int(result[0]) == 1
    current_count = int(result[1])

    if not allowed:
        oldest_score = float(result[2])
        retry_after = max(1, int(oldest_score + window_seconds - now) + 1)
        reset_time = int(now + retry_after)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Try again in {retry_after} seconds.",
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(reset_time),
            },
        )

    remaining = max(0, limit - current_count)
    reset_time = int(now + window_seconds)
    return {
        "limit": limit,
        "remaining": remaining,
        "reset": reset_time,
    }
