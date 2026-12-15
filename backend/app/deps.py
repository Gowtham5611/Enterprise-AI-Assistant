"""FastAPI dependencies for DB, Redis, authentication, RBAC, and rate limiting."""

import uuid
from collections.abc import AsyncGenerator, Callable
from typing import Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.rate_limit import check_rate_limit, get_client_ip
from app.core.security import decode_token
from app.db.models import User
from app.db.session import get_db_session

bearer_scheme = HTTPBearer(auto_error=False)
_redis_client: Any = None


async def get_redis_client() -> Any:
    """Return a shared async Redis client (or None when CACHE_BACKEND=dynamodb)."""
    global _redis_client
    settings = get_settings()
    if settings.active_cache_backend == "dynamodb":
        return None
    if _redis_client is None:
        import redis.asyncio as aioredis

        _redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis_client


def set_redis_client(client: Any) -> None:
    """Override the Redis client (used in tests)."""
    global _redis_client
    _redis_client = client


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Database session dependency."""
    async for session in get_db_session():
        yield session


async def get_redis() -> Any:
    """Redis client dependency."""
    return await get_redis_client()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate Bearer JWT and return the active User."""
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Missing bearer token")

    payload = decode_token(credentials.credentials, expected_type="access")
    sub = payload.get("sub")
    if not sub:
        raise UnauthorizedError("Invalid token subject")

    try:
        user_id = uuid.UUID(str(sub))
    except ValueError as exc:
        raise UnauthorizedError("Invalid token subject") from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or getattr(user, "status", "active") != "active":
        raise UnauthorizedError("User not found or inactive")
    from app.core.logging import user_id_ctx

    user_id_ctx.set(str(user.id))
    return user


def require_roles(*allowed_roles: str) -> Callable[..., Any]:
    """Dependency factory enforcing RBAC roles."""

    async def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError(f"Role '{current_user.role}' is not authorized for this resource")
        return current_user

    return _role_checker


async def rate_limit_ip(
    request: Request,
    redis_client: Any = Depends(get_redis),
) -> None:
    """Apply IP-based rate limiting."""
    ip = get_client_ip(request)
    await check_rate_limit(redis_client, f"ip:{ip}")


async def rate_limit_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    redis_client: Any = Depends(get_redis),
) -> User:
    """Apply user-based rate limiting (and IP fallback)."""
    ip = get_client_ip(request)
    await check_rate_limit(redis_client, f"user:{current_user.id}:ip:{ip}")
    return current_user
