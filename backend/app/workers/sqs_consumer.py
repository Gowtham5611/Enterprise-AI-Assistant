"""Standalone SQS long-polling consumer for LocalStack / container worker mode."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger
from app.services.ingestion.pipeline import ingest_document
from app.services.job_store import get_job_store

logger = get_logger(__name__)


async def _handle_ingest_message(payload: dict[str, Any]) -> None:
    import inspect

    from app.services.retrieval.embed_limiter import sanitize_provider_error

    doc_id = str(payload["document_id"])
    continuation = int(payload.get("continuation", 0) or 0)
    store = get_job_store()
    await store.update_job(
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
        outcome = await ingest_document(doc_id, **kwargs)
        if outcome != "continued":
            await store.update_job(
                doc_id,
                job_type="ingest",
                document_id=doc_id,
                status="READY",
                stage="indexed",
                progress_percent=100,
            )
    except Exception as exc:
        await store.update_job(
            doc_id,
            job_type="ingest",
            document_id=doc_id,
            status="FAILED",
            stage="failed",
            error=sanitize_provider_error(exc) or "Document processing failed",
        )
        raise


def poll_once(queue_url: str, *, sqs_client: Any = None, wait_seconds: int = 5) -> int:
    """Long-poll `queue_url` once, process received jobs, and delete on success."""
    settings = get_settings()
    if sqs_client is None:
        import boto3

        sqs_client = boto3.client(
            "sqs",
            region_name=settings.AWS_REGION,
            endpoint_url=settings.AWS_ENDPOINT_URL or None,
        )

    resp = sqs_client.receive_message(
        QueueUrl=queue_url,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=wait_seconds,
    )
    messages = resp.get("Messages", [])
    processed = 0
    for msg in messages:
        receipt = msg["ReceiptHandle"]
        payload = json.loads(msg.get("Body") or "{}")
        try:
            asyncio.run(_handle_ingest_message(payload))
            sqs_client.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
            processed += 1
        except Exception as exc:
            # Leave message un-deleted so visibility expires and DLQ handles maxReceiveCount=3.
            logger.error("sqs_consumer_message_failed", error=str(exc))
    return processed


def run_consumer_loop() -> None:
    """Run continuous SQS long-polling loop when QUEUE_BACKEND=sqs."""
    settings = get_settings()
    if not settings.SQS_QUEUE_URL:
        raise RuntimeError("SQS_QUEUE_URL must be configured for sqs_consumer")
    logger.info("sqs_consumer_started", queue_url=settings.SQS_QUEUE_URL)
    while True:
        try:
            poll_once(settings.SQS_QUEUE_URL, wait_seconds=settings.SQS_WAIT_SECONDS)
        except KeyboardInterrupt:
            break
        except Exception as exc:
            logger.warning("sqs_consumer_poll_error", error=str(exc))
            time.sleep(2)


if __name__ == "__main__":
    run_consumer_loop()
