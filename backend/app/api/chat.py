"""Chat SSE streaming and conversation management endpoints."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ForbiddenError, NotFoundError
from app.core.rate_limit import get_client_ip
from app.db.models import AuditLog, Conversation, Message, User
from app.deps import get_current_user, get_db, get_redis, rate_limit_user
from app.schemas.chat import (
    ChatRequest,
    ConversationDetailOut,
    ConversationOut,
    ConversationRenameRequest,
)
from app.schemas.common import MessageResponse
from app.services.rag.chain import stream_rag_chat

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", dependencies=[Depends(rate_limit_user)])
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> StreamingResponse:
    """Stream an AI answer with citations over Server-Sent Events (SSE)."""
    from app.services.quotas import enforce_chat_quota

    await enforce_chat_quota(db, current_user)
    conversation: Conversation | None = None
    if payload.conversation_id:
        res = await db.execute(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == payload.conversation_id)
        )
        conversation = res.scalar_one_or_none()
        if conversation is None:
            raise NotFoundError("Conversation not found")
        if conversation.user_id != current_user.id and current_user.role != "admin":
            raise ForbiddenError("Cannot access another user's conversation")
        history = [
            {"role": m.role, "content": m.content}
            for m in (conversation.messages or [])[-10:]
        ]
    else:
        title = payload.question.strip()[:80]
        conversation = Conversation(user_id=current_user.id, title=title)
        db.add(conversation)
        await db.flush()
        history = []

    user_msg = Message(
        conversation_id=conversation.id,
        role="user",
        content=payload.question.strip(),
        citations=[],
    )
    db.add(user_msg)
    await db.commit()
    await db.refresh(conversation)

    return StreamingResponse(
        stream_rag_chat(
            db,
            redis_client,
            current_user,
            conversation,
            payload.question,
            history,
            detail_mode=payload.effective_mode,
            is_disconnected=request.is_disconnected,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationOut]:
    """List the current user's conversations."""
    res = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
    )
    return [ConversationOut.model_validate(c) for c in res.scalars().all()]


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetailOut:
    """Fetch a conversation and its messages (hiding debug_info for non-admins)."""
    res = await db.execute(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id)
    )
    conv = res.scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation not found")
    if conv.user_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Cannot access another user's conversation")

    detail = ConversationDetailOut.model_validate(conv)
    if current_user.role != "admin":
        for msg in detail.messages:
            msg.debug_info = None
    return detail


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
async def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationRenameRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationOut:
    """Rename a conversation."""
    res = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = res.scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation not found")
    if conv.user_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Cannot modify another user's conversation")

    conv.title = payload.title.strip()
    await db.commit()
    await db.refresh(conv)
    return ConversationOut.model_validate(conv)


@router.delete("/conversations/{conversation_id}", response_model=MessageResponse)
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete a conversation and all its messages."""
    res = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = res.scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation not found")
    if conv.user_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Cannot delete another user's conversation")

    await db.delete(conv)
    await db.commit()
    return MessageResponse(message="Conversation deleted")


@router.get("/conversations/{conversation_id}/export")
async def export_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    format: Literal["md", "pdf"] = Query("md"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export a conversation as Markdown or PDF."""
    res = await db.execute(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id)
    )
    conv = res.scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation not found")
    if conv.user_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Cannot export another user's conversation")

    lines = [f"# {conv.title}\n"]
    for msg in conv.messages:
        lines.append(f"## {msg.role.capitalize()}\n\n{msg.content}\n")
        if msg.citations:
            cites = ", ".join(
                f"{c.get('filename')} (p. {c.get('page')})" for c in msg.citations
            )
            lines.append(f"*Sources: {cites}*\n")

    md_text = "\n".join(lines)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="chat.export",
            resource_type="conversation",
            resource_id=str(conv.id),
            details={"format": format},
            ip_address=get_client_ip(request),
        )
    )
    await db.commit()

    if format == "pdf":
        from app.services.reports.exporter import export_report_pdf

        pdf_bytes = export_report_pdf(conv.title, md_text)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="chat-{conv.id}.pdf"'},
        )

    return Response(
        content=md_text,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="chat-{conv.id}.md"'},
    )
