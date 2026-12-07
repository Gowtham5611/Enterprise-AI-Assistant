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


async def process_ingest_payload(payload: dict[str, Any]) -> None:
    """Run idempotent ingestion for a single SQS message payload and update JobStatusStore."""
    from app.services.ingestion.pipeline import ingest_document
    from app.services.job_store import get_job_store

    doc_id = str(payload["document_id"])
    job_store = get_job_store()
    await job_store.update_job(
        doc_id,
        job_type="ingest",
        document_id=doc_id,
        status="PROCESSING",
        stage="processing",
        progress_percent=10,
    )
    try:
        await ingest_document(doc_id)
        await job_store.update_job(
            doc_id,
            job_type="ingest",
            document_id=doc_id,
            status="READY",
            stage="indexed",
            progress_percent=100,
        )
    except Exception as exc:
        await job_store.update_job(
            doc_id,
            job_type="ingest",
            document_id=doc_id,
            status="FAILED",
            stage="failed",
            error=str(exc)[:1000],
        )
        raise


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """SQS Lambda handler (batch_size=1) with ReportBatchItemFailures support."""
    failures: list[dict[str, str]] = []
    for record in event.get("Records", []):
        msg_id = str(record.get("messageId") or "")
        try:
            body = json.loads(record.get("body") or "{}")
            asyncio.run(process_ingest_payload(body))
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
