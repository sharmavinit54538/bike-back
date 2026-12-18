"""
Redis-backed fixed-window rate limiter dependency with graceful degradation.
"""
from typing import Callable, Optional

from fastapi import Depends, Request

from app.core.config import settings
from app.core.exceptions import RateLimitError
from app.database.redis import get_redis
from app.utils.helpers import get_client_ip


async def check_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """Increment rate limit bucket in Redis and raise RateLimitError if exceeded."""
    if not settings.RATE_LIMIT_ENABLED:
        return
    try:
        redis = get_redis()
        redis_key = f"rl:{key}"
        current = await redis.incr(redis_key)
        if current == 1:
            await redis.expire(redis_key, window_seconds)
        if current > limit:
            ttl = await redis.ttl(redis_key)
            raise RateLimitError(
                message="Too many requests. Please slow down and try again shortly.",
                retry_after=max(1, int(ttl)) if ttl and ttl > 0 else window_seconds,
            )
    except RateLimitError:
        raise
    except Exception:
        # Fail-open if Redis is temporarily unreachable in dev/fallback
        return


def rate_limiter(
    bucket: str,
    limit: int,
    window_seconds: int = 60,
    key_func: Optional[Callable[[Request], str]] = None,
):
    """FastAPI dependency factory for route-level rate limiting."""

    async def _dependency(request: Request) -> None:
        identifier = key_func(request) if key_func else get_client_ip(request)
        await check_rate_limit(f"{bucket}:{identifier}", limit, window_seconds)

    return Depends(_dependency)
