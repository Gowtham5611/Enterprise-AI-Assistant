"""Self-service user profile endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.deps import get_current_user, get_db, rate_limit_user
from app.schemas.auth import UserOut
from app.schemas.user import UserUpdateMe
from app.services.quotas import get_user_quota_summary

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
async def get_profile(current_user: User = Depends(get_current_user)) -> UserOut:
    """Get current user's profile."""
    return UserOut.model_validate(current_user)


@router.get("/me/quotas")
async def get_my_quotas(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Return current user's effective usage limits and live consumption meters."""
    summary = await get_user_quota_summary(db, current_user)
    return summary.to_dict()


@router.patch("/me", response_model=UserOut, dependencies=[Depends(rate_limit_user)])
async def update_profile(
    payload: UserUpdateMe,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Update current user's name, department, or preferences."""
    if payload.name is not None:
        current_user.name = payload.name.strip()
    if payload.department is not None:
        current_user.department = payload.department.strip()
    if payload.preferences is not None:
        merged = dict(current_user.preferences or {})
        merged.update(payload.preferences)
        current_user.preferences = merged

    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return UserOut.model_validate(current_user)
