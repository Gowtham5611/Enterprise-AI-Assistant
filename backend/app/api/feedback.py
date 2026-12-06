"""Feedback endpoints for assistant message ratings."""

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import Feedback, Message, User
from app.deps import get_current_user, get_db, rate_limit_user
from app.schemas.chat import FeedbackCreateRequest, FeedbackOut

router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.post(
    "",
    response_model=FeedbackOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_user)],
)
async def submit_feedback(
    payload: FeedbackCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FeedbackOut:
    """Record thumbs up/down feedback on an assistant message."""
    res = await db.execute(select(Message).where(Message.id == payload.message_id))
    msg = res.scalar_one_or_none()
    if msg is None:
        raise NotFoundError("Message not found")

    fb = Feedback(
        message_id=msg.id,
        user_id=current_user.id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(fb)
    await db.commit()
    await db.refresh(fb)
    return FeedbackOut.model_validate(fb)
