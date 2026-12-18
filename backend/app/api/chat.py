"""Chat SSE streaming and conversation management endpoints."""

import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.rate_limit import get_client_ip
from app.db.models import AuditLog, Conversation, Document, Message, User
from app.deps import get_current_user, get_db, get_redis, rate_limit_user
from app.schemas.chat import (
    ChatAttachmentPromoteRequest,
    ChatAttachmentUploadUrlRequest,
    ChatRequest,
    ConversationDetailOut,
    ConversationOut,
    ConversationRenameRequest,
)
from app.schemas.common import MessageResponse
from app.schemas.document import DocumentOut
from app.services import storage
from app.services.permissions import apply_document_access_filter
from app.services.rag.chain import stream_rag_chat

router = APIRouter(prefix="/chat", tags=["chat"])
_CHAT_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


@router.post("/attachments/upload-url", status_code=status.HTTP_201_CREATED)
async def create_chat_attachment_upload_url(
    payload: ChatAttachmentUploadUrlRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Generate a pre-signed PUT URL under uploads/chat/<user>/ (24h lifecycle)."""
    from app.api.documents import sanitize_filename
    from app.services.quotas import enforce_image_analysis_quota
    from app.storage import get_storage_backend

    settings = get_settings()
    safe_name = sanitize_filename(payload.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in _CHAT_IMAGE_EXTS:
        raise AppError(
            f"Unsupported attachment type '{ext}'. Allowed: .png, .jpg, .jpeg, .webp",
            code="UNSUPPORTED_FILE_TYPE",
        )
    max_bytes = settings.CHAT_ATTACHMENT_MAX_SIZE_MB * 1024 * 1024
    if payload.size_bytes > max_bytes:
        raise AppError(
            f"Attachment exceeds {settings.CHAT_ATTACHMENT_MAX_SIZE_MB} MB limit",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    await enforce_image_analysis_quota(db, current_user, requested_items=1)
    att_id = uuid.uuid4()
    storage_key = f"uploads/chat/{current_user.id}/{att_id}/{safe_name}"
    backend = get_storage_backend()
    try:
        upload_url = backend.generate_presigned_put_url(
            key=storage_key,
            content_type=payload.content_type or "image/png",
            max_bytes=max_bytes,
            expires_in=settings.PRESIGNED_URL_TTL_SECONDS,
        )
        direct_s3 = True
    except NotImplementedError:
        upload_url = "/api/v1/chat/attachments/upload"
        direct_s3 = False

    return {
        "attachment_id": str(att_id),
        "storage_key": storage_key,
        "filename": safe_name,
        "upload_url": upload_url,
        "direct_s3": direct_s3,
        "max_bytes": max_bytes,
        "expires_in": settings.PRESIGNED_URL_TTL_SECONDS,
    }


@router.post("/attachments/upload", status_code=status.HTTP_201_CREATED)
async def upload_chat_attachment(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Direct multipart upload fallback for local mode chat image attachments."""
    from app.api.documents import sanitize_filename
    from app.services.ingestion.images import sanitize_and_render_image
    from app.services.quotas import enforce_image_analysis_quota

    settings = get_settings()
    safe_name = sanitize_filename(file.filename or "attachment.png")
    ext = Path(safe_name).suffix.lower()
    if ext not in _CHAT_IMAGE_EXTS:
        raise AppError(
            f"Unsupported attachment type '{ext}'. Allowed: .png, .jpg, .jpeg, .webp",
            code="UNSUPPORTED_FILE_TYPE",
        )
    data = await file.read()
    max_bytes = settings.CHAT_ATTACHMENT_MAX_SIZE_MB * 1024 * 1024
    if not data or len(data) > max_bytes:
        raise AppError(
            f"Attachment is empty or exceeds {settings.CHAT_ATTACHMENT_MAX_SIZE_MB} MB limit",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    await enforce_image_analysis_quota(db, current_user, requested_items=1)
    san = sanitize_and_render_image(data, ext=ext, filename=safe_name)
    att_id = uuid.uuid4()
    storage_key = f"uploads/chat/{current_user.id}/{att_id}/{Path(safe_name).stem}.webp"
    storage.upload_bytes(storage_key, san.webp_bytes, "image/webp")
    return {
        "attachment_id": str(att_id),
        "storage_key": storage_key,
        "filename": safe_name,
        "mime_type": "image/webp",
        "size_bytes": len(san.webp_bytes),
    }


@router.post(
    "/attachments/promote",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def promote_chat_attachment_to_kb(
    payload: ChatAttachmentPromoteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentOut:
    """Promote a chat image attachment into an indexed knowledge base document."""
    import hashlib

    from app.api.documents import (
        _doc_to_out,
        _enqueue_ingestion,
        _ensure_worker_ready,
        _get_doc_or_404,
        sanitize_filename,
    )
    from app.services.job_store import get_job_store
    from app.services.quotas import enforce_document_quota

    expected_prefix = f"uploads/chat/{current_user.id}/"
    if not payload.storage_key.startswith(expected_prefix):
        raise ForbiddenError("Cannot promote an attachment owned by another user")

    raw = storage.download_bytes(payload.storage_key)
    await enforce_document_quota(
        db, current_user, incoming_files=1, incoming_bytes=len(raw)
    )
    safe_name = sanitize_filename(payload.filename)
    key_ext = Path(payload.storage_key).suffix.lower()
    ext = key_ext if key_ext in _CHAT_IMAGE_EXTS else Path(safe_name).suffix.lower()
    if ext not in _CHAT_IMAGE_EXTS:
        safe_name = f"{Path(safe_name).stem}.webp"
        ext = ".webp"
    elif ext == ".webp" and Path(safe_name).suffix.lower() != ".webp":
        safe_name = f"{Path(safe_name).stem}.webp"
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(ext, "image/png")

    doc_id = uuid.uuid4()
    doc_key = f"uploads/{current_user.id}/{doc_id}/{safe_name}"
    storage.upload_bytes(doc_key, raw, mime)

    doc = Document(
        id=doc_id,
        owner_id=current_user.id,
        filename=safe_name,
        mime=mime,
        size=len(raw),
        status="queued",
        stage="queued",
        progress_percent=0,
        content_hash=hashlib.sha256(raw).hexdigest(),
        visibility=payload.visibility,
        department=current_user.department,
        tags=["chat-promoted"],
        folder="/chat-attachments",
        storage_key=doc_key,
    )
    db.add(doc)
    await db.commit()

    await get_job_store().put_job(
        {
            "job_id": str(doc.id),
            "owner_id": str(current_user.id),
            "job_type": "ingest",
            "status": "QUEUED",
            "stage": "queued",
            "progress_percent": 0,
            "document_id": str(doc.id),
        }
    )
    if settings_or := get_settings():
        if settings_or.active_queue_backend != "sqs":
            _ensure_worker_ready()
            _enqueue_ingestion(doc.id)

    loaded = await _get_doc_or_404(db, doc.id)
    return _doc_to_out(loaded)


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
    expected_prefix = f"uploads/chat/{current_user.id}/"
    for att in payload.attachments:
        if not att.storage_key.startswith(expected_prefix):
            raise ForbiddenError("Invalid chat attachment ownership")

    resolved_doc_ids: list[str] | None = None
    if payload.document_ids is not None:
        if len(payload.document_ids) == 0:
            resolved_doc_ids = []
        else:
            unique_req_ids = list(dict.fromkeys(payload.document_ids))
            allowed_rows = (
                await db.execute(
                    apply_document_access_filter(select(Document.id), current_user).where(
                        Document.id.in_(unique_req_ids)
                    )
                )
            ).scalars().all()
            if not allowed_rows:
                raise ForbiddenError("You do not have permission to search the selected documents")
            allowed_set = {str(did) for did in allowed_rows}
            resolved_doc_ids = [str(did) for did in unique_req_ids if str(did) in allowed_set]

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
        if payload.answer_mode is not None:
            conversation.answer_mode = payload.answer_mode
        if resolved_doc_ids is not None:
            conversation.document_ids = resolved_doc_ids
        history = [
            {"role": m.role, "content": m.content}
            for m in (conversation.messages or [])[-10:]
        ]
    else:
        title = payload.question.strip()[:80]
        conversation = Conversation(
            user_id=current_user.id,
            title=title,
            answer_mode=payload.answer_mode or "ground_only",
            document_ids=resolved_doc_ids or [],
        )
        db.add(conversation)
        await db.flush()
        history = []

    effective_answer_mode = (
        payload.answer_mode or getattr(conversation, "answer_mode", "ground_only") or "ground_only"
    )
    effective_doc_ids = list(getattr(conversation, "document_ids", []) or [])
    att_dicts = [a.model_dump() for a in payload.attachments]
    user_msg = Message(
        conversation_id=conversation.id,
        role="user",
        content=payload.question.strip(),
        citations=[],
        attachments=att_dicts,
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
            answer_mode=effective_answer_mode,
            attachments=att_dicts,
            document_ids=effective_doc_ids,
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
