# Ingestion Queue Root Cause & Debug Report (2026-12-06)

## Symptom
Uploaded documents (e.g. `FINAL_REPORT.pdf` and `.txt` files) remain in `status="queued"` with `page_count=0` indefinitely in DEV MODE, while `/api/v1/documents/upload` either times out (>30s) or returns `201 Created` with `status="queued"` that never progresses.

## Reproduction Evidence
1. Started DEV MODE backend via `backend\.venv\Scripts\python.exe -u scripts\run_local_backend.py` (SQLite `local_demo.db`, `QDRANT_URL=local://...`, `FakeRedis`, `ALLOW_LOCAL_FALLBACKS=false`).
2. Uploaded `repro_test.txt` and `FINAL_REPORT_repro.pdf` via `POST /api/v1/documents/upload`:
   - Client hit `httpx.ReadTimeout: timed out` after 30s.
   - Backend log (`task-1905`) showed `kombu` blocking the FastAPI event loop:
     ```text
     Connection to Redis lost: Retry (0/20) now.
     Connection to Redis lost: Retry (1/20) in 1.00 second.
     Connection to Redis lost: Retry (2/20) in 1.00 second.
     ...
     ```

## Root Causes Identified
1. **Broken DEV MODE dispatch condition (`backend/app/api/documents.py`, `_enqueue_ingestion`)**:
   - `_enqueue_ingestion` only used in-process execution when `settings.ALLOW_LOCAL_FALLBACKS` was `True`.
   - When `ALLOW_LOCAL_FALLBACKS=False` (the default to ensure real embeddings/LLM are used), DEV MODE fell through to `process_document_task.delay(str(doc_id))` even though neither Redis nor a Celery worker was running.
2. **Synchronous `kombu` retry blocking + swallowed exception**:
   - Calling `.delay()` synchronously inside the async FastAPI handler blocked the event loop for 20 Redis connection retries (~40s), then caught and swallowed the `OperationalError` with `logger.warning("celery_enqueue_failed", ...)`.
   - Because `await db.commit()` had already committed `status="queued"` before `_enqueue_ingestion()`, the document stayed `"queued"` in the DB indefinitely with `page_count=0`.
3. **No startup recovery or worker liveness check**:
   - No background worker queue was started or verified alive in DEV MODE, and documents stuck in `queued`/`parsing`/`chunking`/`embedding` were never recovered on restart.
4. **No `stage` / `progress_percent` observability**:
   - The `Document` model lacked `stage` and `progress_percent` fields, and the UI had no live progress bar or polling/SSE updates while indexing.
