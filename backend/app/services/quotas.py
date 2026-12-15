"""Per-user quota calculation and enforcement across documents, chat, vision, and research."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import ForbiddenError, RateLimitError
from app.db.models import AgentRun, Conversation, Document, Message, UsageLog, User


@dataclass
class UserQuotaSummary:
    """Effective quota limits and current usage for a single user."""

    max_documents: int
    documents_used: int
    max_storage_mb: int
    storage_bytes_used: int
    daily_chat_messages: int
    chat_messages_today: int
    daily_image_analyses: int
    image_analyses_today: int
    daily_research_jobs: int
    research_jobs_today: int

    def to_dict(self) -> dict[str, object]:
        return {
            "limits": {
                "max_documents": self.max_documents,
                "max_storage_mb": self.max_storage_mb,
                "daily_chat_messages": self.daily_chat_messages,
                "daily_image_analyses": self.daily_image_analyses,
                "daily_research_jobs": self.daily_research_jobs,
            },
            "usage": {
                "documents_used": self.documents_used,
                "storage_bytes_used": self.storage_bytes_used,
                "storage_mb_used": round(self.storage_bytes_used / (1024 * 1024), 2),
                "chat_messages_today": self.chat_messages_today,
                "image_analyses_today": self.image_analyses_today,
                "research_jobs_today": self.research_jobs_today,
            },
        }


def resolve_user_limits(user: User) -> dict[str, int]:
    """Return effective limits applying per-user overrides over global defaults."""
    settings = get_settings()
    return {
        "max_documents": (
            int(user.quota_max_documents)
            if user.quota_max_documents is not None
            else settings.DEFAULT_QUOTA_MAX_DOCUMENTS
        ),
        "max_storage_mb": (
            int(user.quota_max_storage_mb)
            if user.quota_max_storage_mb is not None
            else settings.DEFAULT_QUOTA_MAX_STORAGE_MB
        ),
        "daily_chat_messages": (
            int(user.quota_daily_chat_messages)
            if user.quota_daily_chat_messages is not None
            else settings.DEFAULT_QUOTA_DAILY_CHAT_MESSAGES
        ),
        "daily_image_analyses": (
            int(user.quota_daily_image_analyses)
            if user.quota_daily_image_analyses is not None
            else settings.DEFAULT_QUOTA_DAILY_IMAGE_ANALYSES
        ),
        "daily_research_jobs": (
            int(user.quota_daily_research_jobs)
            if user.quota_daily_research_jobs is not None
            else settings.DEFAULT_QUOTA_DAILY_RESEARCH_JOBS
        ),
    }


async def get_user_quota_summary(db: AsyncSession, user: User) -> UserQuotaSummary:
    """Compute effective quota limits and real-time usage counts for `user`."""
    limits = resolve_user_limits(user)
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

    doc_row = (
        await db.execute(
            select(
                func.count(Document.id),
                func.coalesce(func.sum(Document.size), 0),
            ).where(Document.owner_id == user.id)
        )
    ).one()
    docs_used = int(doc_row[0] or 0)
    bytes_used = int(doc_row[1] or 0)

    chat_today = int(
        (
            await db.execute(
                select(func.count(Message.id))
                .join(Conversation, Message.conversation_id == Conversation.id)
                .where(
                    Conversation.user_id == user.id,
                    Message.role == "user",
                    Message.created_at >= day_start,
                )
            )
        ).scalar()
        or 0
    )

    vision_today = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(UsageLog.prompt_tokens), 0)).where(
                    UsageLog.user_id == user.id,
                    UsageLog.endpoint == "vision_analyze",
                    UsageLog.created_at >= day_start,
                )
            )
        ).scalar()
        or 0
    )

    research_today = int(
        (
            await db.execute(
                select(func.count(AgentRun.id)).where(
                    AgentRun.user_id == user.id,
                    AgentRun.created_at >= day_start,
                )
            )
        ).scalar()
        or 0
    )

    return UserQuotaSummary(
        max_documents=limits["max_documents"],
        documents_used=docs_used,
        max_storage_mb=limits["max_storage_mb"],
        storage_bytes_used=bytes_used,
        daily_chat_messages=limits["daily_chat_messages"],
        chat_messages_today=chat_today,
        daily_image_analyses=limits["daily_image_analyses"],
        image_analyses_today=vision_today,
        daily_research_jobs=limits["daily_research_jobs"],
        research_jobs_today=research_today,
    )


async def enforce_document_quota(
    db: AsyncSession,
    user: User,
    *,
    incoming_files: int = 1,
    incoming_bytes: int = 0,
) -> UserQuotaSummary:
    """Enforce per-user document count and storage usage limits."""
    summary = await get_user_quota_summary(db, user)
    if summary.documents_used + incoming_files > summary.max_documents:
        raise ForbiddenError(
            f"Document upload limit reached ({summary.documents_used}/{summary.max_documents}). "
            "Delete older documents or ask an administrator to adjust your usage limit.",
            code="DOCUMENT_QUOTA_EXCEEDED",
        )
    max_bytes = summary.max_storage_mb * 1024 * 1024
    if summary.storage_bytes_used + incoming_bytes > max_bytes:
        raise ForbiddenError(
            f"Storage usage limit reached ({summary.storage_bytes_used // (1024 * 1024)}/"
            f"{summary.max_storage_mb} MB). Delete older files or contact an administrator.",
            code="STORAGE_QUOTA_EXCEEDED",
        )
    return summary


async def enforce_chat_quota(db: AsyncSession, user: User) -> UserQuotaSummary:
    """Enforce daily per-user chat message usage limit."""
    summary = await get_user_quota_summary(db, user)
    if summary.chat_messages_today >= summary.daily_chat_messages:
        raise RateLimitError(
            f"Daily chat message usage limit reached ({summary.chat_messages_today}/"
            f"{summary.daily_chat_messages} per day). Resets at 00:00 UTC."
        )
    return summary


async def enforce_image_analysis_quota(
    db: AsyncSession,
    user: User,
    *,
    requested_items: int = 1,
) -> UserQuotaSummary:
    """Enforce daily per-user image analysis usage limit."""
    summary = await get_user_quota_summary(db, user)
    if summary.image_analyses_today + requested_items > summary.daily_image_analyses:
        raise RateLimitError(
            f"Daily image analysis usage limit reached ({summary.image_analyses_today}/"
            f"{summary.daily_image_analyses} per day). Resets at 00:00 UTC."
        )
    return summary


async def enforce_research_quota(db: AsyncSession, user: User) -> UserQuotaSummary:
    """Enforce daily per-user multi-agent / research job usage limit."""
    summary = await get_user_quota_summary(db, user)
    if summary.research_jobs_today >= summary.daily_research_jobs:
        raise RateLimitError(
            f"Daily research job usage limit reached ({summary.research_jobs_today}/"
            f"{summary.daily_research_jobs} per day). Resets at 00:00 UTC."
        )
    return summary


async def record_image_analysis_usage(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    count: int = 1,
    model: str = "vision",
) -> None:
    """Persist daily image-analysis quota consumption into UsageLog."""
    if count <= 0:
        return
    db.add(
        UsageLog(
            user_id=user_id,
            endpoint="vision_analyze",
            model=model,
            prompt_tokens=count,
            completion_tokens=0,
            latency_ms=0,
            cache_hit=False,
        )
    )
    await db.flush()
