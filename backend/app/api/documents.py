"""Document upload, listing, permissions, download, and preview endpoints."""

import io
import re
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.core.rate_limit import get_client_ip
from app.db.models import AuditLog, Document, DocumentAccess, User
from app.deps import get_current_user, get_db, get_redis, rate_limit_user
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.document import (
    ConfirmUploadRequest,
    DocumentOut,
    DocumentPageOut,
    DocumentUpdateRequest,
    PresignedUploadRequest,
    PresignedUploadResponse,
    VisibilityType,
)
from app.services import storage
from app.services.permissions import apply_document_access_filter, can_access_document
from app.services.quotas import enforce_document_quota

router = APIRouter(prefix="/documents", tags=["documents"])
logger = get_logger(__name__)

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".xls",
    ".csv",
    ".txt",
    ".md",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_ZIP_RATIO = 100


def validate_file_magic_and_safety(data: bytes, ext: str, filename: str) -> None:
    """Validate uploaded file bytes by magic signature and protect against zip bombs."""
    if ext in IMAGE_EXTENSIONS:
        from app.services.ingestion.images import sanitize_and_render_image

        sanitize_and_render_image(data, ext=ext, filename=filename)
        return
    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise AppError(
                f"File '{filename}' does not have a valid PDF signature",
                code="INVALID_FILE_SIGNATURE",
            )
    elif ext in {".docx", ".xlsx", ".pptx"}:
        if not data.startswith(b"PK\x03\x04"):
            raise AppError(
                f"File '{filename}' does not have a valid Office OpenXML signature",
                code="INVALID_FILE_SIGNATURE",
            )
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                total_uncompressed = sum(info.file_size for info in zf.infolist())
                if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise AppError(
                        f"File '{filename}' uncompressed contents exceed safety limit",
                        code="ZIP_BOMB_DETECTED",
                    )
                if len(data) > 0 and (total_uncompressed / len(data)) > MAX_ZIP_RATIO:
                    raise AppError(
                        f"File '{filename}' compression ratio exceeds safety limit",
                        code="ZIP_BOMB_DETECTED",
                    )
        except zipfile.BadZipFile as exc:
            raise AppError(
                f"File '{filename}' is a corrupted archive",
                code="CORRUPTED_FILE",
            ) from exc
    elif ext == ".xls":
        if not (data.startswith(b"\xd0\xcf\x11\xe0") or data.startswith(b"PK\x03\x04")):
            raise AppError(
                f"File '{filename}' does not have a valid XLS signature",
                code="INVALID_FILE_SIGNATURE",
            )
    elif ext in {".csv", ".txt", ".md"}:
        if b"\x00" in data[:4096]:
            raise AppError(
                f"File '{filename}' appears to be binary rather than text",
                code="INVALID_FILE_SIGNATURE",
            )


def sanitize_filename(filename: str) -> str:
    """Sanitize uploaded filename against path traversal and unsafe characters."""
    base = Path(filename or "untitled.txt").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    if not cleaned:
        cleaned = "document.txt"
    return cleaned[:200]


def _ensure_worker_ready() -> None:
    """Verify an ingestion worker (local DEV queue or Redis/Celery) is reachable before queueing."""
    from app.workers.local_worker import is_dev_mode, is_local_worker_alive

    settings = get_settings()
    if is_dev_mode() or settings.ALLOW_LOCAL_FALLBACKS:
        if not is_local_worker_alive():
            raise AppError(
                "Ingestion worker is not running. Start the backend cleanly to enable uploads.",
                code="WORKER_UNAVAILABLE",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return
    try:
        import redis as sync_redis

        client = sync_redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.5)
        client.ping()
    except Exception as exc:
        raise AppError(
            f"Ingestion queue (Redis/Celery) is unreachable: {exc}",
            code="WORKER_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc


def _enqueue_ingestion(doc_id: uuid.UUID) -> None:
    from app.workers.local_worker import enqueue_local_ingestion, is_dev_mode

    settings = get_settings()
    if is_dev_mode() or settings.ALLOW_LOCAL_FALLBACKS:
        enqueue_local_ingestion(str(doc_id))
        return
    from app.workers.tasks import process_document_task

    process_document_task.delay(str(doc_id))


async def _get_doc_or_404(db: AsyncSession, doc_id: uuid.UUID) -> Document:
    result = await db.execute(
        select(Document)
        .options(selectinload(Document.access_entries), selectinload(Document.owner))
        .where(Document.id == doc_id)
    )
    doc = result.scalar_one_or_none()
    if doc is None:
        raise NotFoundError("Document not found")
    return doc


def _doc_to_out(doc: Document) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    if getattr(doc, "owner", None) is not None:
        out.owner_email = doc.owner.email
    return out


@router.post(
    "/upload",
    response_model=list[DocumentOut],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_user)],
)
async def upload_documents(
    request: Request,
    files: list[UploadFile] = File(...),
    visibility: VisibilityType = Form("private"),
    department: str | None = Form(None),
    folder: str = Form("/"),
    tags: str = Form(""),
    allowed_roles: str = Form(""),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: object = Depends(get_redis),
) -> list[DocumentOut]:
    """Upload one or more documents, store in MinIO, and queue ingestion."""
    settings = get_settings()
    max_bytes = settings.UPLOAD_MAX_SIZE_MB * 1024 * 1024
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    role_list = [r.strip() for r in allowed_roles.split(",") if r.strip()]
    target_dept = (department or current_user.department).strip()

    data_items: list[tuple[UploadFile, str, str, bytes]] = []
    total_incoming = 0
    for upload in files:
        safe_name = sanitize_filename(upload.filename or "file.txt")
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise AppError(
                f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
                code="UNSUPPORTED_FILE_TYPE",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        data = await upload.read()
        if len(data) == 0:
            raise AppError(f"File '{safe_name}' is empty", code="EMPTY_FILE")
        max_file_bytes = (
            min(max_bytes, settings.IMAGE_UPLOAD_MAX_SIZE_MB * 1024 * 1024)
            if ext in IMAGE_EXTENSIONS
            else max_bytes
        )
        if len(data) > max_file_bytes:
            raise AppError(
                f"File '{safe_name}' exceeds {max_file_bytes // (1024 * 1024)} MB limit",
                code="FILE_TOO_LARGE",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )
        validate_file_magic_and_safety(data, ext, safe_name)
        total_incoming += len(data)
        data_items.append((upload, safe_name, ext, data))

    await enforce_document_quota(
        db,
        current_user,
        incoming_files=len(data_items),
        incoming_bytes=total_incoming,
    )

    created_docs: list[Document] = []
    docs_to_enqueue: list[Document] = []
    for upload, safe_name, _ext, data in data_items:
        import hashlib

        content_hash = hashlib.sha256(data).hexdigest()
        dup_stmt = apply_document_access_filter(
            select(Document).where(
                Document.content_hash == content_hash,
                Document.status == "indexed",
            ),
            current_user,
        )
        existing_dup = (
            await db.execute(dup_stmt.order_by(Document.created_at.desc()).limit(1))
        ).scalar_one_or_none()
        if existing_dup is None:
            _ensure_worker_ready()

        doc_id = uuid.uuid4()
        storage_key = f"uploads/{current_user.id}/{doc_id}/{safe_name}"
        mime = upload.content_type or "application/octet-stream"
        storage.upload_bytes(storage_key, data, mime)

        if existing_dup is not None:
            doc = Document(
                id=doc_id,
                owner_id=current_user.id,
                filename=safe_name,
                mime=mime,
                size=len(data),
                status="indexed",
                stage=f"indexed (duplicate of {existing_dup.filename})",
                progress_percent=100,
                content_hash=content_hash,
                page_count=existing_dup.page_count,
                extracted_pages=existing_dup.extracted_pages,
                visibility=visibility,
                department=target_dept,
                tags=tag_list,
                folder=folder.strip() or "/",
                storage_key=storage_key,
            )
        else:
            doc = Document(
                id=doc_id,
                owner_id=current_user.id,
                filename=safe_name,
                mime=mime,
                size=len(data),
                status="queued",
                stage="queued",
                progress_percent=0,
                content_hash=content_hash,
                visibility=visibility,
                department=target_dept,
                tags=tag_list,
                folder=folder.strip() or "/",
                storage_key=storage_key,
            )
            docs_to_enqueue.append(doc)
        db.add(doc)
        await db.flush()

        if visibility == "custom_roles":
            for role_name in role_list:
                db.add(DocumentAccess(document_id=doc.id, role=role_name))

        db.add(
            AuditLog(
                user_id=current_user.id,
                action="document.upload",
                resource_type="document",
                resource_id=str(doc.id),
                details={
                    "filename": safe_name,
                    "visibility": visibility,
                    "size": len(data),
                    "duplicate_of": str(existing_dup.id) if existing_dup else None,
                },
                ip_address=get_client_ip(request),
            )
        )
        created_docs.append(doc)

    await db.commit()
    if not (
        settings.active_storage_backend == "s3" and settings.active_queue_backend == "sqs"
    ):
        for doc in docs_to_enqueue:
            try:
                _enqueue_ingestion(doc.id)
            except Exception as exc:
                doc.status = "failed"
                doc.stage = "failed"
                doc.error = f"Failed to enqueue ingestion: {exc}"
                await db.commit()
                raise AppError(
                    doc.error,
                    code="WORKER_UNAVAILABLE",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc

    from app.services.retrieval.cache import invalidate_semantic_cache

    await invalidate_semantic_cache(redis_client)

    # Reload with access_entries and owner
    reloaded: list[DocumentOut] = []
    for doc in created_docs:
        loaded = await _get_doc_or_404(db, doc.id)
        reloaded.append(_doc_to_out(loaded))
    return reloaded


@router.post(
    "/upload-url",
    response_model=PresignedUploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_user)],
)
async def create_presigned_upload_url(
    payload: PresignedUploadRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PresignedUploadResponse:
    """Create pending document metadata and return a 5-min pre-signed S3 PUT URL."""
    from app.services.job_store import get_job_store
    from app.storage import PRESIGNED_ALLOWED_EXTENSIONS, get_storage_backend

    settings = get_settings()
    safe_name = sanitize_filename(payload.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in PRESIGNED_ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(PRESIGNED_ALLOWED_EXTENSIONS))
        raise AppError(
            f"Unsupported file type '{ext}' for direct upload. Allowed: {allowed}",
            code="UNSUPPORTED_FILE_TYPE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    max_mb = (
        settings.CLOUD_UPLOAD_MAX_SIZE_MB if settings.is_aws_mode else settings.UPLOAD_MAX_SIZE_MB
    )
    if ext in IMAGE_EXTENSIONS:
        max_mb = min(max_mb, settings.IMAGE_UPLOAD_MAX_SIZE_MB)
    max_bytes = max_mb * 1024 * 1024
    if payload.size_bytes > max_bytes:
        raise AppError(
            f"File '{safe_name}' exceeds {max_mb} MB limit",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    await enforce_document_quota(
        db,
        current_user,
        incoming_files=1,
        incoming_bytes=payload.size_bytes,
    )

    storage_backend = get_storage_backend()
    doc_id = uuid.uuid4()
    storage_key = f"uploads/{current_user.id}/{doc_id}/{safe_name}"
    try:
        upload_url = storage_backend.generate_presigned_put_url(
            key=storage_key,
            content_type=payload.content_type or "application/octet-stream",
            max_bytes=max_bytes,
            expires_in=settings.PRESIGNED_URL_TTL_SECONDS,
        )
    except NotImplementedError as exc:
        raise AppError(
            str(exc),
            code="PRESIGNED_UPLOAD_UNSUPPORTED",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    target_dept = (payload.department or current_user.department).strip()
    doc = Document(
        id=doc_id,
        owner_id=current_user.id,
        filename=safe_name,
        mime=payload.content_type or "application/octet-stream",
        size=payload.size_bytes,
        status="pending_upload",
        stage="pending_upload",
        progress_percent=0,
        visibility=payload.visibility,
        department=target_dept,
        tags=[t.strip() for t in payload.tags if t.strip()],
        folder=payload.folder.strip() or "/",
        storage_key=storage_key,
    )
    db.add(doc)
    await db.flush()
    if payload.visibility == "custom_roles":
        for role_name in payload.allowed_roles:
            if role_name.strip():
                db.add(DocumentAccess(document_id=doc.id, role=role_name.strip()))

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="document.presign",
            resource_type="document",
            resource_id=str(doc.id),
            details={"filename": safe_name, "storage_key": storage_key, "size": payload.size_bytes},
            ip_address=get_client_ip(request),
        )
    )
    await db.commit()
    await get_job_store().put_job(
        {
            "job_id": str(doc.id),
            "owner_id": str(current_user.id),
            "job_type": "ingest",
            "status": "PENDING_UPLOAD",
            "stage": "pending_upload",
            "progress_percent": 0,
            "document_id": str(doc.id),
        }
    )
    return PresignedUploadResponse(
        document_id=doc.id,
        upload_url=upload_url,
        storage_key=storage_key,
        expires_in=settings.PRESIGNED_URL_TTL_SECONDS,
        max_bytes=max_bytes,
        storage_backend=settings.active_storage_backend,
    )


@router.post(
    "/confirm",
    response_model=DocumentOut,
    dependencies=[Depends(rate_limit_user)],
)
async def confirm_presigned_upload(
    payload: ConfirmUploadRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: object = Depends(get_redis),
) -> DocumentOut:
    """Verify uploaded S3 object exists and mark document QUEUED for ingestion."""
    from app.services.job_store import get_job_store
    from app.services.retrieval.cache import invalidate_semantic_cache
    from app.storage import get_storage_backend

    settings = get_settings()
    doc = await _get_doc_or_404(db, payload.document_id)
    if doc.owner_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Only the document owner or admin can confirm this upload")

    try:
        meta = get_storage_backend().head_object(doc.storage_key)
    except Exception as exc:
        raise AppError(
            f"Uploaded object not found in storage: {exc}",
            code="UPLOAD_OBJECT_MISSING",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    obj_size = int(meta.get("size", 0) or 0)
    ext = Path(doc.filename).suffix.lower()
    max_mb = (
        settings.CLOUD_UPLOAD_MAX_SIZE_MB if settings.is_aws_mode else settings.UPLOAD_MAX_SIZE_MB
    )
    if ext in IMAGE_EXTENSIONS:
        max_mb = min(max_mb, settings.IMAGE_UPLOAD_MAX_SIZE_MB)
    if obj_size <= 0 or obj_size > max_mb * 1024 * 1024:
        raise AppError(
            f"Uploaded file size ({obj_size} bytes) is invalid or exceeds {max_mb} MB limit",
            code="INVALID_UPLOAD_SIZE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    doc.size = obj_size
    if doc.status == "pending_upload":
        doc.status = "queued"
        doc.stage = "queued"
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="document.upload_confirm",
            resource_type="document",
            resource_id=str(doc.id),
            details={"storage_key": doc.storage_key, "size": obj_size},
            ip_address=get_client_ip(request),
        )
    )
    await db.commit()
    await get_job_store().update_job(
        str(doc.id),
        status="QUEUED",
        stage="queued",
        progress_percent=0,
    )
    await invalidate_semantic_cache(redis_client)

    # In S3 + SQS mode, S3 ObjectCreated -> Lambda ingest_trigger enqueues SQS cleanly.
    if settings.active_queue_backend != "sqs":
        _ensure_worker_ready()
        _enqueue_ingestion(doc.id)

    loaded = await _get_doc_or_404(db, doc.id)
    return _doc_to_out(loaded)


@router.get("", response_model=PaginatedResponse[DocumentOut])
async def list_documents(
    status_filter: str | None = Query(None, alias="status"),
    folder: str | None = Query(None),
    tag: str | None = Query(None),
    search: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[DocumentOut]:
    """List documents visible to the current user with filtering and pagination."""
    stmt = select(Document).options(
        selectinload(Document.access_entries), selectinload(Document.owner)
    )
    stmt = apply_document_access_filter(stmt, current_user)

    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if folder:
        stmt = stmt.where(Document.folder == folder)
    if search:
        stmt = stmt.where(Document.filename.ilike(f"%{search.strip()}%"))

    all_matching = (await db.execute(stmt.order_by(Document.created_at.desc()))).scalars().all()
    if tag:
        all_matching = [d for d in all_matching if tag in (d.tags or [])]

    total = len(all_matching)
    start = (page - 1) * page_size
    items = all_matching[start : start + page_size]

    return PaginatedResponse(
        items=[_doc_to_out(d) for d in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{doc_id}", response_model=DocumentOut)
async def get_document(
    doc_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: object = Depends(get_redis),
) -> DocumentOut:
    """Get metadata for a single document."""
    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to view this document")
    return DocumentOut.model_validate(doc)


@router.patch("/{doc_id}", response_model=DocumentOut)
async def update_document(
    doc_id: uuid.UUID,
    payload: DocumentUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: object = Depends(get_redis),
) -> DocumentOut:
    """Update document visibility, tags, folder, or explicit role/user access."""
    doc = await _get_doc_or_404(db, doc_id)
    if current_user.role != "admin" and doc.owner_id != current_user.id:
        raise ForbiddenError("Only the document owner or an admin can update permissions")

    if payload.visibility is not None:
        doc.visibility = payload.visibility
    if payload.department is not None:
        doc.department = payload.department.strip()
    if payload.tags is not None:
        doc.tags = payload.tags
    if payload.folder is not None:
        doc.folder = payload.folder.strip() or "/"

    if payload.allowed_roles is not None or payload.allowed_user_ids is not None:
        for existing in list(doc.access_entries):
            await db.delete(existing)
        await db.flush()
        for role_name in payload.allowed_roles or []:
            db.add(DocumentAccess(document_id=doc.id, role=role_name))
        for uid in payload.allowed_user_ids or []:
            db.add(DocumentAccess(document_id=doc.id, user_id=uid))

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="document.update",
            resource_type="document",
            resource_id=str(doc.id),
            details={"visibility": doc.visibility, "department": doc.department},
            ip_address=get_client_ip(request),
        )
    )
    await db.commit()
    updated = await _get_doc_or_404(db, doc_id)

    try:
        from app.services.retrieval.cache import invalidate_semantic_cache
        from app.services.retrieval.vector_store import update_document_permissions_in_qdrant

        roles_for_qdrant = [e.role for e in updated.access_entries if e.role] + [
            str(e.user_id) for e in updated.access_entries if e.user_id
        ]
        await update_document_permissions_in_qdrant(
            updated.id, updated.visibility, updated.department, roles_for_qdrant
        )
        await invalidate_semantic_cache(redis_client)
    except Exception as exc:
        logger.warning("permission_sync_failed", document_id=str(doc_id), error=str(exc))

    return _doc_to_out(updated)


@router.delete("/{doc_id}", response_model=MessageResponse)
async def delete_document(
    doc_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: object = Depends(get_redis),
) -> MessageResponse:
    """Delete a document from MinIO, Qdrant, and PostgreSQL."""
    doc = await _get_doc_or_404(db, doc_id)
    if current_user.role != "admin" and doc.owner_id != current_user.id:
        raise ForbiddenError("Only the document owner or an admin can delete this document")

    storage.delete_object(doc.storage_key)

    try:
        from app.services.retrieval.vector_store import delete_document_vectors

        await delete_document_vectors(doc.id)
    except ImportError:
        pass

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="document.delete",
            resource_type="document",
            resource_id=str(doc.id),
            details={"filename": doc.filename},
            ip_address=get_client_ip(request),
        )
    )
    await db.delete(doc)
    await db.commit()
    try:
        from app.services.retrieval.cache import invalidate_semantic_cache

        await invalidate_semantic_cache(redis_client)
    except Exception:
        pass
    return MessageResponse(message="Document deleted")


@router.post("/{doc_id}/reprocess", response_model=DocumentOut)
async def reprocess_document(
    doc_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_client: object = Depends(get_redis),
) -> DocumentOut:
    """Re-queue an existing document for parsing, chunking, and embedding."""
    doc = await _get_doc_or_404(db, doc_id)
    if current_user.role != "admin" and doc.owner_id != current_user.id:
        raise ForbiddenError("Only the document owner or an admin can reprocess this document")

    _ensure_worker_ready()
    doc.status = "queued"
    doc.stage = "queued"
    doc.progress_percent = 0
    doc.error = None
    await db.commit()
    try:
        _enqueue_ingestion(doc.id)
    except Exception as exc:
        doc.status = "failed"
        doc.stage = "failed"
        doc.error = f"Failed to enqueue ingestion: {exc}"
        await db.commit()
        raise AppError(
            doc.error,
            code="WORKER_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    return DocumentOut.model_validate(await _get_doc_or_404(db, doc_id))


@router.get("/{doc_id}/download")
async def download_document(
    doc_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download the original document file."""
    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to download this document")

    data = storage.download_bytes(doc.storage_key)
    return Response(
        content=data,
        media_type=doc.mime,
        headers={"Content-Disposition": f'attachment; filename="{doc.filename}"'},
    )


@router.get("/{doc_id}/file")
async def stream_document_file(
    doc_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve the original uploaded file inline with HTTP Range support for pdf.js."""
    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to view this document")

    data = storage.download_bytes(doc.storage_key)
    total = len(data)
    range_hdr = request.headers.get("range")
    base_headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f'inline; filename="{doc.filename}"',
        "Cache-Control": "private, max-age=60",
    }
    if range_hdr and range_hdr.startswith("bytes="):
        spec = range_hdr[6:].split(",")[0].strip()
        start_s, _, end_s = spec.partition("-")
        start = int(start_s) if start_s else 0
        end = int(end_s) if end_s else max(0, total - 1)
        end = min(end, max(0, total - 1))
        if start <= end and start < total:
            chunk = data[start : end + 1]
            return Response(
                content=chunk,
                status_code=status.HTTP_206_PARTIAL_CONTENT,
                media_type=doc.mime,
                headers={
                    **base_headers,
                    "Content-Range": f"bytes {start}-{end}/{total}",
                    "Content-Length": str(len(chunk)),
                },
            )
    return Response(
        content=data,
        media_type=doc.mime,
        headers={**base_headers, "Content-Length": str(total)},
    )


@router.get("/{doc_id}/pages", response_model=list[DocumentPageOut])
async def get_document_pages(
    doc_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentPageOut]:
    """Return extracted text pages for preview."""
    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to view this document")

    return [DocumentPageOut(**p) for p in (doc.extracted_pages or [])]


@router.post("/{doc_id}/analyze-more", response_model=DocumentOut)
async def analyze_more_document_images(
    doc_id: uuid.UUID,
    max_items: int = Query(default=15, ge=1, le=30),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentOut:
    """Analyze additional skipped visual items for an indexed document within user quotas."""
    from app.config import get_settings
    from app.services.ingestion.multimodal import run_multimodal_extraction
    from app.services.quotas import enforce_image_analysis_quota, record_image_analysis_usage
    from app.services.retrieval.vector_store import upsert_document_chunks

    doc = await _get_doc_or_404(db, doc_id)
    if current_user.role != "admin" and doc.owner_id != current_user.id:
        raise ForbiddenError(
            "Only the document owner or an admin can run additional visual analysis"
        )

    cov = dict(doc.coverage_report or {})
    remaining_raw = list(cov.get("vision_remaining_items") or [])
    if not remaining_raw:
        return _doc_to_out(doc)

    target_batch = remaining_raw[:max_items]
    await enforce_image_analysis_quota(db, current_user, requested_items=len(target_batch))

    target_ids = {str(item.get("item_id", "")) for item in target_batch if item.get("item_id")}
    allowed_roles: list[str] = []
    for entry in doc.access_entries or []:
        if entry.role:
            allowed_roles.append(entry.role)
        if entry.user_id:
            allowed_roles.append(str(entry.user_id))

    raw_bytes = storage.download_bytes(doc.storage_key)
    start_idx = int(cov.get("chunks", 0))
    mm_out = await run_multimodal_extraction(
        raw_bytes,
        document_id=str(doc.id),
        filename=doc.filename,
        mime=doc.mime,
        department=doc.department,
        visibility=doc.visibility,
        allowed_roles=allowed_roles,
        owner_id=str(doc.owner_id),
        start_chunk_index=start_idx,
        max_vision_items=len(target_ids),
        specific_item_ids=target_ids,
    )

    if mm_out.chunks:
        settings = get_settings()
        doc_sig = f"{doc.content_hash or doc.id}:{settings.EMBEDDING_MODEL}"
        await upsert_document_chunks(
            db,
            doc.id,
            mm_out.chunks,
            doc_hash=doc_sig,
            clear_existing=False,
        )
    if mm_out.vision_items_analyzed > 0:
        await record_image_analysis_usage(
            db, current_user.id, count=mm_out.vision_items_analyzed
        )

    analyzed_now = mm_out.vision_items_analyzed
    cov["vision_items_analyzed"] = int(cov.get("vision_items_analyzed", 0)) + analyzed_now
    cov["figures_analysed"] = int(cov.get("figures_analysed", 0)) + analyzed_now
    cov["chunks"] = int(cov.get("chunks", 0)) + len(mm_out.chunks)
    cov["vision_remaining_items"] = [
        item for item in remaining_raw if str(item.get("item_id", "")) not in target_ids
    ]
    doc.coverage_report = cov
    await db.commit()
    return _doc_to_out(await _get_doc_or_404(db, doc.id))


@router.get("/{doc_id}/figures/{figure_name}")
async def get_document_figure(
    doc_id: uuid.UUID,
    figure_name: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve a cropped PDF/document figure image for authorized users."""
    from pathlib import Path

    from app.services.ingestion.multimodal import FIGURES_ROOT

    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to view this document")

    safe_fig = Path(figure_name).name
    derived_key = f"derived/{doc.id}/figures/{safe_fig}"
    try:
        blob = storage.download_bytes(derived_key)
        media = "image/webp" if safe_fig.endswith(".webp") else "image/png"
        return Response(content=blob, media_type=media)
    except Exception:
        pass
    fig_path = FIGURES_ROOT / str(doc.id) / safe_fig
    if not fig_path.is_file():
        raise NotFoundError("Figure not found")
    return Response(content=fig_path.read_bytes(), media_type="image/png")


def _ensure_page_preview_asset(doc: Document, page: int) -> tuple[str, float | None, float | None]:
    """Ensure `derived/<doc_id>/pages/p<page>.webp` exists in storage and return key + dims."""
    if page < 1:
        raise NotFoundError("Invalid page number")
    key = f"derived/{doc.id}/pages/p{page}.webp"
    page_w: float | None = None
    page_h: float | None = None
    for entry in doc.extracted_pages or []:
        if isinstance(entry, dict) and int(entry.get("page", 0)) == page:
            page_w = entry.get("page_width")
            page_h = entry.get("page_height")
            if entry.get("preview_image_key"):
                key = str(entry["preview_image_key"])
            break

    try:
        storage.head_object(key)
        return key, page_w, page_h
    except Exception:
        pass

    ext = Path(doc.filename).suffix.lower()
    raw = storage.download_bytes(doc.storage_key)
    if ext in IMAGE_EXTENSIONS or doc.mime.startswith("image/"):
        from app.services.ingestion.images import sanitize_and_render_image

        san = sanitize_and_render_image(raw, ext=ext or ".png", filename=doc.filename)
        storage.upload_bytes(key, san.webp_bytes, "image/webp")
        return key, float(san.width), float(san.height)
    if ext == ".pdf" or doc.mime == "application/pdf":
        import fitz

        from app.services.ingestion.multimodal import _render_webp_from_bytes

        with fitz.open(stream=raw, filetype="pdf") as pdf_doc:
            if page > len(pdf_doc):
                raise NotFoundError(f"Page {page} not found")
            pg = pdf_doc[page - 1]
            pix = pg.get_pixmap(dpi=130)
            webp_bytes, _w, _h, _dh = _render_webp_from_bytes(pix.tobytes("png"), max_dim=1400)
            storage.upload_bytes(key, webp_bytes, "image/webp")
            return key, round(float(pg.rect.width), 2), round(float(pg.rect.height), 2)
    raise NotFoundError("Page preview not available for this document format")


@router.get("/{doc_id}/pages/{page}/image")
async def get_document_page_image(
    doc_id: uuid.UUID,
    page: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Stream derived page WebP image bytes directly after permission verification."""
    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to view this document")
    key, _, _ = _ensure_page_preview_asset(doc, page)
    return Response(
        content=storage.download_bytes(key),
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=120"},
    )


@router.get("/{doc_id}/pages/{page}/preview")
async def get_document_page_preview(
    doc_id: uuid.UUID,
    page: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Return a short-lived pre-signed GET URL (or local image endpoint) for page preview."""
    from app.storage import get_storage_backend

    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to view this document")

    key, page_w, page_h = _ensure_page_preview_asset(doc, page)
    settings = get_settings()
    backend = get_storage_backend()
    expires_in = settings.PRESIGNED_URL_TTL_SECONDS
    try:
        preview_url = backend.generate_presigned_get_url(key, expires_in=expires_in)
    except NotImplementedError:
        preview_url = f"/api/v1/documents/{doc.id}/pages/{page}/image"

    return {
        "document_id": str(doc.id),
        "page": page,
        "preview_url": preview_url,
        "expires_in": expires_in,
        "page_width": page_w,
        "page_height": page_h,
    }


@router.get("/{doc_id}/tables/export")
async def export_document_tables_csv(
    doc_id: uuid.UUID,
    page: int | None = Query(default=None, ge=1),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export extracted vision/document tables as CSV (clearly marked AI-extracted)."""
    import csv

    doc = await _get_doc_or_404(db, doc_id)
    if not can_access_document(current_user, doc):
        raise ForbiddenError("You do not have permission to export tables from this document")

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["# AI-extracted, please verify", f"Source: {doc.filename}"])
    found_any = False

    for entry in doc.extracted_pages or []:
        if not isinstance(entry, dict):
            continue
        pno = int(entry.get("page", 1))
        if page is not None and pno != page:
            continue
        for tbl in entry.get("tables") or []:
            if not isinstance(tbl, dict):
                continue
            found_any = True
            title = str(tbl.get("title") or f"Table p.{pno}")
            writer.writerow([f"Page {pno}", title])
            if tbl.get("headers"):
                writer.writerow([str(h) for h in tbl["headers"]])
            for row in tbl.get("rows") or []:
                writer.writerow([str(c) for c in row])
            writer.writerow([])

    if not found_any:
        # Also parse markdown pipe tables from extracted page text if present
        for entry in doc.extracted_pages or []:
            if not isinstance(entry, dict):
                continue
            pno = int(entry.get("page", 1))
            if page is not None and pno != page:
                continue
            for ln in str(entry.get("text") or "").splitlines():
                if "|" in ln and "---" not in ln:
                    cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                    if len(cells) >= 2:
                        found_any = True
                        writer.writerow(cells)

    stem = Path(doc.filename).stem
    return Response(
        content=out.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{stem}_tables.csv"'},
    )


# Keep unused import check clean
_ = func.count
