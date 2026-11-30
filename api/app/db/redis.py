"""
Redis connection management using redis-py async client.
"""

from redis.asyncio import Redis, ConnectionPool

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_redis_pool: ConnectionPool | None = None


def get_redis_pool() -> ConnectionPool:
    """Return a shared Redis connection pool, creating it on first call."""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = ConnectionPool.from_url(
            str(settings.REDIS_URL),
            max_connections=20,
            decode_responses=True,
        )
    return _redis_pool


async def get_redis() -> Redis:
    """Return an async Redis client backed by the shared connection pool."""
    return Redis(connection_pool=get_redis_pool())


async def check_redis_connection() -> bool:
    """Verify the Redis connection is healthy."""
    try:
        redis = await get_redis()
        await redis.ping()
        return True
    except Exception as exc:
        logger.error("Redis health check failed", error=str(exc))
        return False


async def close_redis_pool() -> None:
    """Disconnect from Redis on application shutdown."""
    global _redis_pool
    if _redis_pool is not None:
        await _redis_pool.aclose()
        _redis_pool = None
        logger.info("Redis connection pool closed")
