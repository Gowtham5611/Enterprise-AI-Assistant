"""In-process DEV MODE ingestion worker with startup recovery and liveness tracking."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import Document
from app.db.session import get_session_factory

logger = get_logger(__name__)

_queue: asyncio.Queue[str] | None = None
_worker_task: asyncio.Task[None] | None = None
_active_doc_id: str | None = None
_enqueued_ids: set[str] = set()


def is_dev_mode() -> bool:
    """Return True when running in local DEV MODE (SQLite, local Qdrant, or local storage)."""
    s = get_settings()
    return (
        s.DATABASE_URL.startswith("sqlite")
        or s.QDRANT_URL.startswith("local://")
        or s.QDRANT_URL == "memory://"
        or s.MINIO_ENDPOINT == "local"
    )


def is_local_worker_alive() -> bool:
    """Return True when the in-process worker task is running."""
    return _worker_task is not None and not _worker_task.done() and _queue is not None


def local_queue_length() -> int:
    """Return number of pending items in the in-process queue."""
    return _queue.qsize() if _queue is not None else 0


def local_active_doc_id() -> str | None:
    """Return the document ID currently being processed, if any."""
    return _active_doc_id


async def _worker_loop() -> None:
    global _active_doc_id
    from app.services.ingestion.pipeline import ingest_document

    assert _queue is not None
    logger.info("local_ingestion_worker_started")
    while True:
        doc_id = await _queue.get()
        _active_doc_id = doc_id
        try:
            await ingest_document(doc_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("local_worker_unhandled_error", document_id=doc_id, error=str(exc))
        finally:
            _enqueued_ids.discard(doc_id)
            _active_doc_id = None
            _queue.task_done()


def enqueue_local_ingestion(doc_id: str) -> None:
    """Enqueue a document ID onto the in-process worker queue, failing fast if down."""
    if not is_local_worker_alive() or _queue is None:
        raise RuntimeError("In-process ingestion worker is not running")
    if doc_id in _enqueued_ids:
        return
    _enqueued_ids.add(doc_id)
    _queue.put_nowait(doc_id)


async def recover_stuck_documents(
    max_age_minutes: int = 10, *, include_recent: bool = False
) -> int:
    """Re-enqueue documents stuck in queued/parsing/chunking/embedding."""
    factory = get_session_factory()
    cutoff = datetime.now(UTC) - timedelta(minutes=max_age_minutes)
    stuck_statuses = ("queued", "parsing", "chunking", "embedding")
    recovered = 0
    try:
        async with factory() as db:
            stmt = select(Document).where(Document.status.in_(stuck_statuses))
            if not include_recent:
                stmt = stmt.where(Document.updated_at < cutoff)
            docs = (await db.execute(stmt)).scalars().all()
            for doc in docs:
                doc.status = "queued"
                doc.stage = "queued (recovered)"
                doc.error = None
                recovered += 1
            if recovered:
                await db.commit()
            for doc in docs:
                if is_local_worker_alive():
                    enqueue_local_ingestion(str(doc.id))
                else:
                    from app.workers.tasks import process_document_task

                    process_document_task.delay(str(doc.id))
        if recovered:
            logger.info("stuck_documents_recovered", count=recovered)
    except Exception as exc:
        logger.warning("stuck_document_recovery_failed", error=str(exc))
    return recovered


async def start_local_worker() -> None:
    """Start the in-process ingestion worker and recover any stuck DEV MODE documents."""
    global _queue, _worker_task
    if is_local_worker_alive():
        return
    _queue = asyncio.Queue()
    _enqueued_ids.clear()
    _worker_task = asyncio.create_task(_worker_loop(), name="local-ingestion-worker")
    # Yield once so the loop enters running state
    await asyncio.sleep(0)
    await recover_stuck_documents(max_age_minutes=10, include_recent=True)


async def stop_local_worker() -> None:
    """Gracefully stop the in-process ingestion worker."""
    global _worker_task, _queue, _active_doc_id
    if _worker_task is not None and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None
    _queue = None
    _active_doc_id = None
    _enqueued_ids.clear()
