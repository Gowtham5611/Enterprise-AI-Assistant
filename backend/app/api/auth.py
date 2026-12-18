"""Authentication endpoints: register, login, refresh, logout, me."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    RateLimitError,
    UnauthorizedError,
)
from app.core.rate_limit import check_rate_limit, get_client_ip
from app.core.security import (
    clear_login_failures,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    is_login_locked,
    is_refresh_jti_valid,
    record_login_failure,
    revoke_all_user_refresh_tokens,
    revoke_refresh_jti,
    store_refresh_jti,
    validate_password_policy,
    verify_password,
    was_refresh_jti_used,
)
from app.db.models import AuditLog, User
from app.deps import get_current_user, get_db, get_redis, rate_limit_ip
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterPendingResponse,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.schemas.common import MessageResponse

router = APIRouter(prefix="/auth", tags=["auth"])


async def _issue_tokens(
    user: User, redis_client: Any, *, abs_exp: int | None = None
) -> TokenResponse:
    settings = get_settings()
    access_token = create_access_token(
        subject=str(user.id),
        role=user.role,
        department=user.department,
    )
    refresh_token, jti, ttl = create_refresh_token(subject=str(user.id), abs_exp=abs_exp)
    await store_refresh_jti(redis_client, str(user.id), jti, ttl)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get("/config")
async def auth_config() -> dict[str, object]:
    """Return public authentication capability flags for the UI."""
    settings = get_settings()
    mode = settings.effective_registration_mode
    return {
        "registration_enabled": mode != "invite",
        "registration_mode": mode,
    }


@router.post(
    "/register",
    response_model=None,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_ip)],
)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> AuthResponse | JSONResponse:
    """Register a new employee request (invite / approval / open depending on mode)."""
    settings = get_settings()
    mode = settings.effective_registration_mode
    if mode == "invite":
        raise ForbiddenError(
            "Public self-registration is disabled; contact an administrator for an account."
        )

    client_ip = get_client_ip(request)
    email_norm = payload.email.strip().lower()
    await check_rate_limit(
        redis_client,
        f"register:ip:{client_ip}",
        limit=settings.REGISTER_IP_RATE_LIMIT_PER_HOUR,
        window_seconds=3600,
    )
    await check_rate_limit(
        redis_client,
        f"register:email:{email_norm}",
        limit=settings.REGISTER_EMAIL_RATE_LIMIT_PER_HOUR,
        window_seconds=3600,
    )

    if not payload.terms_accepted:
        raise AppError(
            "You must accept the terms of service and privacy notice to continue.",
            code="TERMS_NOT_ACCEPTED",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Honeypot bot trap: pretend request succeeded without storing anything
    if payload.website.strip():
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=RegisterPendingResponse().model_dump(),
        )

    domain = email_norm.rsplit("@", 1)[-1].lower() if "@" in email_norm else ""
    allowed_domains = {d.strip().lower() for d in settings.ALLOWED_SIGNUP_DOMAINS if d.strip()}
    if allowed_domains and domain not in allowed_domains:
        raise ForbiddenError(
            "Sign-up is restricted to approved organization email domains."
        )

    validate_password_policy(payload.password)

    existing = (await db.execute(select(User).where(User.email == email_norm))).scalar_one_or_none()
    if existing is not None:
        if mode == "open":
            raise ConflictError("An account with this email already exists")
        db.add(
            AuditLog(
                user_id=existing.id,
                action="auth.register.duplicate_suppressed",
                resource_type="user",
                resource_id=str(existing.id),
                details={"mode": mode},
                ip_address=client_ip,
            )
        )
        await db.commit()
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=RegisterPendingResponse().model_dump(),
        )

    auto_domains = {d.strip().lower() for d in settings.AUTO_APPROVE_DOMAINS if d.strip()}
    auto_approved = mode == "open" or (bool(domain) and domain in auto_domains)
    dept_clean = payload.department.strip()

    user = User(
        email=email_norm,
        name=payload.name.strip(),
        hashed_password=hash_password(payload.password),
        role="employee",
        department=dept_clean,
        requested_department=dept_clean,
        status="active" if auto_approved else "pending",
        is_active=auto_approved,
    )
    db.add(user)
    await db.flush()

    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.register" if auto_approved else "auth.register_request",
            resource_type="user",
            resource_id=str(user.id),
            details={"department": dept_clean, "status": user.status, "mode": mode},
            ip_address=client_ip,
        )
    )
    await db.commit()
    await db.refresh(user)

    if auto_approved:
        tokens = await _issue_tokens(user, redis_client)
        return AuthResponse(tokens=tokens, user=UserOut.model_validate(user))

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=RegisterPendingResponse().model_dump(),
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit_ip)],
)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> AuthResponse:
    """Authenticate with email and password."""
    email_norm = payload.email.strip().lower()
    if await is_login_locked(redis_client, email_norm):
        raise RateLimitError("Too many failed login attempts. Try again later.")

    result = await db.execute(select(User).where(User.email == email_norm))
    user = result.scalar_one_or_none()

    if payload.portal == "admin":
        if (
            user is None
            or not verify_password(payload.password, user.hashed_password)
            or user.role != "admin"
            or not user.is_active
            or getattr(user, "status", "active") != "active"
        ):
            await record_login_failure(redis_client, email_norm)
            raise UnauthorizedError("Invalid credentials or insufficient access")
    else:
        if user is None or not verify_password(payload.password, user.hashed_password):
            await record_login_failure(redis_client, email_norm)
            raise UnauthorizedError("Invalid email or password")
        if getattr(user, "status", "active") == "pending":
            raise ForbiddenError(
                "Your account is awaiting administrator approval.",
                code="ACCOUNT_PENDING",
            )
        if not user.is_active or getattr(user, "status", "active") == "disabled":
            raise UnauthorizedError("Account is deactivated")

    await clear_login_failures(redis_client, email_norm)

    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            details={"email": user.email, "portal": payload.portal},
            ip_address=get_client_ip(request),
        )
    )
    await db.commit()

    tokens = await _issue_tokens(user, redis_client)
    return AuthResponse(tokens=tokens, user=UserOut.model_validate(user))


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(rate_limit_ip)])
async def refresh(
    payload: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> TokenResponse:
    """Rotate refresh token with reuse detection."""
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    jti = decoded.get("jti")
    sub = decoded.get("sub")
    if not jti or not sub:
        raise UnauthorizedError("Invalid refresh token")

    if await was_refresh_jti_used(redis_client, str(jti)):
        await revoke_all_user_refresh_tokens(redis_client, str(sub))
        db.add(
            AuditLog(
                action="auth.refresh_reuse_detected",
                resource_type="user",
                resource_id=str(sub),
                details={"jti": str(jti)},
                ip_address=get_client_ip(request),
            )
        )
        await db.commit()
        raise UnauthorizedError("Refresh token reuse detected; all sessions revoked")

    if not await is_refresh_jti_valid(redis_client, str(jti)):
        raise UnauthorizedError("Refresh token has been revoked")

    try:
        user_id = uuid.UUID(str(sub))
    except ValueError as exc:
        raise UnauthorizedError("Invalid token subject") from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise UnauthorizedError("User not found or inactive")

    raw_abs = decoded.get("abs_exp")
    abs_exp = int(raw_abs) if raw_abs is not None else None
    await revoke_refresh_jti(redis_client, str(jti))
    return await _issue_tokens(user, redis_client, abs_exp=abs_exp)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    payload: LogoutRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> MessageResponse:
    """Revoke the provided refresh token and record logout."""
    if payload.refresh_token:
        try:
            decoded = decode_token(payload.refresh_token, expected_type="refresh")
            jti = decoded.get("jti")
            if jti:
                await revoke_refresh_jti(redis_client, str(jti))
        except UnauthorizedError:
            pass

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="auth.logout",
            resource_type="user",
            resource_id=str(current_user.id),
            details={},
            ip_address=get_client_ip(request),
        )
    )
    await db.commit()
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the authenticated user's profile."""
    return UserOut.model_validate(current_user)
