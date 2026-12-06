"""Short-term, long-term summary, and user-preference agent memory."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Message, User
from app.services.llm.provider import LLMProvider


async def get_short_term_history(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    limit: int = 10,
) -> list[dict[str, str]]:
    """Return the last `limit` messages for a conversation."""
    res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    msgs = list(reversed(res.scalars().all()))
    return [{"role": m.role, "content": m.content} for m in msgs]


async def update_long_term_summary(
    db: AsyncSession,
    conversation: Conversation,
    llm: LLMProvider,
) -> str:
    """Summarize conversation history and persist to `conversations.summary`."""
    history = await get_short_term_history(db, conversation.id, limit=20)
    if not history:
        return ""
    transcript = "\n".join(f"{m['role']}: {m['content'][:400]}" for m in history)
    prompt = f"Summarize this conversation in 3 concise bullet points:\n\n{transcript}"
    summary = (await llm.generate("You summarize enterprise conversations.", prompt)).strip()
    conversation.summary = summary
    await db.commit()
    return summary


def get_user_preferences(user: User) -> dict[str, object]:
    """Return stored per-user agent/UI preferences."""
    return dict(user.preferences or {})
