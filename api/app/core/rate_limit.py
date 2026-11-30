"""
Rate limiting for authentication and sensitive endpoints.
Uses Redis when available, with a thread-safe in-memory sliding window fallback.
"""

from collections import defaultdict
from datetime import datetime, timezone
import os
import time
from typing import Callable

from fastapi import HTTPException, Request, status

from app.db.redis import get_redis

# In-memory fallback: client_ip -> list of epoch timestamps
_memory_limits: dict[str, list[float]] = defaultdict(list)


def reset_rate_limits() -> None:
    """Reset all in-memory rate limits (useful for test suites)."""
    _memory_limits.clear()


def get_client_ip(request: Request) -> str:
    """Extract client IP, handling proxies (X-Forwarded-For)."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def rate_limit(max_requests: int = 10, window_seconds: int = 60) -> Callable:
    """
    FastAPI dependency factory that enforces a rate limit per client IP.
    Returns 429 Too Many Requests when the limit is exceeded.
    """

    async def dependency(request: Request) -> None:
        if os.environ.get("TESTING") == "true":
            return
        client_ip = get_client_ip(request)
        rate_key = f"rl:{request.url.path}:{client_ip}"
        now = time.time()

        # Try Redis first
        try:
            redis = await get_redis()
            current = await redis.incr(rate_key)
            if current == 1:
                await redis.expire(rate_key, window_seconds)
            if current > max_requests:
                ttl = await redis.ttl(rate_key)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many requests. Please try again in {max(ttl, 1)} seconds.",
                    headers={"Retry-After": str(max(ttl, 1))},
                )
            return
        except HTTPException:
            raise
        except Exception:
            # Redis is unavailable, fall back to in-memory sliding window
            pass

        # In-memory fallback
        timestamps = _memory_limits[rate_key]
        # Purge expired timestamps
        cutoff = now - window_seconds
        _memory_limits[rate_key] = [t for t in timestamps if t > cutoff]

        if len(_memory_limits[rate_key]) >= max_requests:
            retry_after = int(window_seconds - (now - _memory_limits[rate_key][0])) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many requests. Please try again in {retry_after} seconds.",
                headers={"Retry-After": str(retry_after)},
            )

        _memory_limits[rate_key].append(now)

    return dependency
