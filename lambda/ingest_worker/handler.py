"""AWS Lambda SQS ingestion worker: parses, chunks, embeds, upserts Qdrant, updates job status."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

# Ensure backend package is importable whether bundled via zip root or repo checkout.
_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = _ROOT / "backend"
if _BACKEND.exists() and str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))


async def process_ingest_payload(
    payload: dict[str, Any],
    *,
    deadline_monotonic: float | None = None,
) -> str:
    """Run idempotent ingestion for a single SQS message payload and update JobStatusStore."""
    import inspect

    from app.services.ingestion.pipeline import ingest_document
    from app.services.job_store import get_job_store
    from app.services.retrieval.embed_limiter import sanitize_provider_error

    doc_id = str(payload["document_id"])
    continuation = int(payload.get("continuation", 0) or 0)
    job_store = get_job_store()
    await job_store.update_job(
        doc_id,
        job_type="ingest",
        document_id=doc_id,
        status="PROCESSING",
        stage="processing" if continuation == 0 else "resuming processing",
        progress_percent=10 if continuation == 0 else None,
    )
    try:
        sig = inspect.signature(ingest_document)
        kwargs: dict[str, Any] = {}
        if "continuation" in sig.parameters:
            kwargs["continuation"] = continuation
        if "deadline_monotonic" in sig.parameters:
            kwargs["deadline_monotonic"] = deadline_monotonic
        outcome = await ingest_document(doc_id, **kwargs)
        if outcome != "continued":
            await job_store.update_job(
                doc_id,
                job_type="ingest",
                document_id=doc_id,
                status="READY",
                stage="indexed",
                progress_percent=100,
            )
        return outcome
    except Exception as exc:
        await job_store.update_job(
            doc_id,
            job_type="ingest",
            document_id=doc_id,
            status="FAILED",
            stage="failed",
            error=sanitize_provider_error(exc) or "Document processing failed",
        )
        raise


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """SQS Lambda handler (batch_size=1) with ReportBatchItemFailures support."""
    import time

    from app.config import get_settings

    deadline_monotonic: float | None = None
    rem_fn = getattr(context, "get_remaining_time_in_millis", None)
    if callable(rem_fn):
        try:
            rem_ms = int(rem_fn())
            safety_ms = get_settings().INGEST_SAFETY_MARGIN_SECONDS * 1000
            deadline_monotonic = time.monotonic() + max(5.0, (rem_ms - safety_ms) / 1000.0)
        except Exception:
            deadline_monotonic = None

    failures: list[dict[str, str]] = []
    for record in event.get("Records", []):
        msg_id = str(record.get("messageId") or "")
        try:
            body = json.loads(record.get("body") or "{}")
            asyncio.run(process_ingest_payload(body, deadline_monotonic=deadline_monotonic))
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "level": "ERROR",
                        "event": "ingest_worker_failed",
                        "messageId": msg_id,
                        "error": str(exc),
                    }
                )
            )
            if msg_id:
                failures.append({"itemIdentifier": msg_id})
    return {"batchItemFailures": failures}
