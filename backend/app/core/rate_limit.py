"""Fixed-window per-user and per-IP rate limiting backed by Redis or DynamoDB."""

import time
from typing import Any

from fastapi import Request

from app.config import get_settings
from app.core.errors import RateLimitError
from app.core.logging import get_logger
from app.services.cache_backend import get_cache_backend

logger = get_logger(__name__)


async def check_rate_limit(
    redis_client: Any,
    key: str,
    limit: int | None = None,
    window_seconds: int = 60,
) -> None:
    """Enforce a fixed-window rate limit using Redis locally or DynamoDB in AWS mode."""
    backend = get_cache_backend(redis_client, purpose="ratelimit")
    if backend is None:
        return

    settings = get_settings()
    max_requests = limit or settings.RATE_LIMIT_PER_MINUTE
    bucket = int(time.time() // window_seconds)
    limit_key = f"ratelimit:{key}:{bucket}"

    try:
        current = await backend.incr(limit_key, ttl_seconds=window_seconds)
        if current > max_requests:
            raise RateLimitError(
                f"Rate limit of {max_requests} requests per {window_seconds}s exceeded"
            )
    except RateLimitError:
        raise
    except Exception as exc:
        logger.warning("rate_limit_backend_error", error=str(exc))


def get_client_ip(request: Request) -> str:
    """Extract client IP address from headers or socket."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"
