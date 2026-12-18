"""Password hashing (Argon2), password policy, lockout, and JWT rotation/reuse detection."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import get_settings
from app.core.errors import AppError, UnauthorizedError

_password_hasher = PasswordHasher()

COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "1234567890",
        "123456789a",
        "admin12345",
        "changeme12",
        "changeme123",
        "company123",
        "enterprise1",
        "letmein123",
        "password12",
        "password123",
        "password1234",
        "qwerty1234",
        "welcome123",
    }
)


def validate_password_policy(password: str) -> None:
    """Enforce password complexity: >= 10 chars, upper, lower, digit, not common."""
    if len(password) < 10:
        raise AppError("Password must be at least 10 characters long", code="WEAK_PASSWORD")
    if not re.search(r"[A-Z]", password):
        raise AppError("Password must contain an uppercase letter", code="WEAK_PASSWORD")
    if not re.search(r"[a-z]", password):
        raise AppError("Password must contain a lowercase letter", code="WEAK_PASSWORD")
    if not re.search(r"\d", password):
        raise AppError("Password must contain a digit", code="WEAK_PASSWORD")
    normalized = password.strip().lower()
    if normalized in COMMON_PASSWORDS:
        raise AppError("Password is too common; choose a stronger passphrase", code="WEAK_PASSWORD")


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    try:
        return _password_hasher.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def create_access_token(
    subject: str,
    role: str,
    department: str,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    settings = get_settings()
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "department": department,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "exp": expire,
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(
    subject: str,
    expires_delta: timedelta | None = None,
    abs_exp: int | None = None,
) -> tuple[str, str, int]:
    """Create a signed JWT refresh token enforcing the 8-hour absolute session ceiling."""
    settings = get_settings()
    now = datetime.now(UTC)
    max_delta = timedelta(hours=settings.REFRESH_TOKEN_EXPIRE_HOURS)
    requested_delta = expires_delta or max_delta
    effective_delta = min(requested_delta, max_delta) if expires_delta is None else requested_delta

    if abs_exp is not None:
        abs_dt = datetime.fromtimestamp(abs_exp, tz=UTC)
        if abs_dt <= now:
            raise UnauthorizedError("Session absolute limit reached; please sign in again")
        expire = min(now + effective_delta, abs_dt)
        final_abs_exp = abs_exp
    else:
        expire = now + effective_delta
        final_abs_exp = int((now + max_delta).timestamp())

    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": subject,
        "type": "refresh",
        "jti": jti,
        "abs_exp": final_abs_exp,
        "exp": expire,
        "iat": now,
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    ttl_seconds = max(1, int((expire - now).total_seconds()))
    return token, jti, ttl_seconds


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    """Decode and validate a JWT token, supporting zero-downtime secret rotation."""
    settings = get_settings()
    keys = [settings.JWT_SECRET_KEY]
    if settings.JWT_PREVIOUS_SECRET_KEY:
        keys.append(settings.JWT_PREVIOUS_SECRET_KEY)

    payload: dict[str, Any] | None = None
    last_exc: Exception | None = None
    for key in keys:
        try:
            payload = jwt.decode(token, key, algorithms=[settings.JWT_ALGORITHM])
            break
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedError("Token has expired") from exc
        except jwt.InvalidTokenError as exc:
            last_exc = exc

    if payload is None:
        raise UnauthorizedError("Invalid authentication token") from last_exc

    if expected_type and payload.get("type") != expected_type:
        raise UnauthorizedError(f"Expected {expected_type} token")
    return payload


async def store_refresh_jti(redis_client: Any, user_id: str, jti: str, ttl_seconds: int) -> None:
    """Persist an active refresh token JTI in Redis or DynamoDB cache backend."""
    if redis_client is not None:
        await redis_client.setex(f"refresh_jti:{jti}", max(1, ttl_seconds), user_id)
        await redis_client.sadd(f"user_refresh_jtis:{user_id}", jti)
        await redis_client.expire(f"user_refresh_jtis:{user_id}", max(1, ttl_seconds))
        return
    from app.services.cache_backend import get_cache_backend

    backend = get_cache_backend(None, purpose="cache")
    if backend is not None:
        await backend.set(f"refresh_jti:{jti}", user_id, max(1, ttl_seconds))


async def is_refresh_jti_valid(redis_client: Any, jti: str) -> bool:
    """Check whether a refresh token JTI is active."""
    if redis_client is not None:
        val = await redis_client.get(f"refresh_jti:{jti}")
        return val is not None and val != "revoked"
    from app.services.cache_backend import get_cache_backend

    backend = get_cache_backend(None, purpose="cache")
    if backend is None:
        return True
    val = await backend.get(f"refresh_jti:{jti}")
    return val is not None and val != "revoked"


async def was_refresh_jti_used(redis_client: Any, jti: str) -> bool:
    """Return True if this JTI was previously rotated/revoked (reuse attack indicator)."""
    if redis_client is not None:
        return (await redis_client.get(f"refresh_used:{jti}")) is not None
    from app.services.cache_backend import get_cache_backend

    backend = get_cache_backend(None, purpose="cache")
    if backend is None:
        return False
    return (await backend.get(f"refresh_used:{jti}")) is not None


async def revoke_refresh_jti(redis_client: Any, jti: str, ttl_seconds: int = 28800) -> None:
    """Revoke a refresh token JTI and mark it as used for reuse detection."""
    if redis_client is not None:
        await redis_client.delete(f"refresh_jti:{jti}")
        await redis_client.setex(f"refresh_used:{jti}", max(1, ttl_seconds), "1")
        return
    from app.services.cache_backend import get_cache_backend

    backend = get_cache_backend(None, purpose="cache")
    if backend is not None:
        await backend.set(f"refresh_jti:{jti}", "revoked", max(1, ttl_seconds))
        await backend.set(f"refresh_used:{jti}", "1", max(1, ttl_seconds))


async def revoke_all_user_refresh_tokens(redis_client: Any, user_id: str) -> None:
    """Revoke every active refresh token for a user upon reuse detection."""
    if redis_client is None:
        return
    set_key = f"user_refresh_jtis:{user_id}"
    jtis = await redis_client.smembers(set_key)
    for jti in jtis:
        await redis_client.delete(f"refresh_jti:{jti}")
    await redis_client.delete(set_key)


async def record_login_failure(redis_client: Any, email: str) -> int:
    """Increment failed login counter and return current failure count."""
    if redis_client is None:
        return 0
    settings = get_settings()
    key = f"login_fail:{email}"
    count = await redis_client.incr(key)
    if count == 1:
        await redis_client.expire(key, settings.LOGIN_LOCKOUT_SECONDS)
    return int(count)


async def is_login_locked(redis_client: Any, email: str) -> bool:
    """Return True if the account is temporarily locked out due to repeated failures."""
    if redis_client is None:
        return False
    settings = get_settings()
    val = await redis_client.get(f"login_fail:{email}")
    return val is not None and int(val) >= settings.LOGIN_MAX_FAILURES


async def clear_login_failures(redis_client: Any, email: str) -> None:
    """Clear failed login counter after a successful login."""
    if redis_client is None:
        return
    await redis_client.delete(f"login_fail:{email}")
