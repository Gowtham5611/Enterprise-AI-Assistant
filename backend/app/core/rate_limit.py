"""Redis-backed per-user and per-IP rate limiting."""

import time
from typing import Any

from fastapi import Request

from app.config import get_settings
from app.core.errors import RateLimitError
from app.core.logging import get_logger

logger = get_logger(__name__)


async def check_rate_limit(
    redis_client: Any,
    key: str,
    limit: int | None = None,
    window_seconds: int = 60,
) -> None:
    """Enforce a fixed-window rate limit using Redis."""
    if redis_client is None:
        return

    settings = get_settings()
    max_requests = limit or settings.RATE_LIMIT_PER_MINUTE
    bucket = int(time.time() // window_seconds)
    redis_key = f"ratelimit:{key}:{bucket}"

    try:
        current = await redis_client.incr(redis_key)
        if current == 1:
            await redis_client.expire(redis_key, window_seconds)
        if current > max_requests:
            raise RateLimitError(
                f"Rate limit of {max_requests} requests per {window_seconds}s exceeded"
            )
    except RateLimitError:
        raise
    except Exception as exc:
        logger.warning("rate_limit_redis_error", error=str(exc))


def get_client_ip(request: Request) -> str:
    """Extract client IP address from headers or socket."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"
