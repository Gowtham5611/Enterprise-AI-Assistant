"""Queue backend abstraction: Celery / local worker vs Amazon SQS."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
_custom_queue_backend: QueueBackend | None = None


class QueueBackend(ABC):
    """Unified background job queueing interface."""

    @abstractmethod
    def enqueue_ingest(self, payload: dict[str, Any], *, delay_seconds: int = 0) -> str | None:
        """Enqueue a document ingestion job."""

    @abstractmethod
    def enqueue_report(self, payload: dict[str, Any]) -> str | None:
        """Enqueue an asynchronous report/agent job."""


class CeleryQueueBackend(QueueBackend):
    """Enqueue jobs onto the local asyncio worker (dev fallback) or Celery."""

    def enqueue_ingest(self, payload: dict[str, Any], *, delay_seconds: int = 0) -> str | None:
        from app.workers.local_worker import enqueue_local_ingestion, is_dev_mode
        from app.workers.tasks import process_document_task

        settings = get_settings()
        doc_id = str(payload["document_id"])
        if is_dev_mode() or settings.ALLOW_LOCAL_FALLBACKS:
            enqueue_local_ingestion(doc_id)
            return doc_id
        res = (
            process_document_task.apply_async(args=[doc_id], countdown=delay_seconds)
            if delay_seconds > 0
            else process_document_task.delay(doc_id)
        )
        return str(getattr(res, "id", doc_id))

    def enqueue_report(self, payload: dict[str, Any]) -> str | None:
        # Local agent/report endpoints execute inline in local mode.
        return str(payload.get("job_id") or "")


class SQSQueueBackend(QueueBackend):
    """Send ingestion and report job messages to Amazon SQS."""

    def __init__(
        self,
        ingest_queue_url: str,
        report_queue_url: str = "",
        region_name: str = "ap-south-1",
        endpoint_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.ingest_queue_url = ingest_queue_url
        self.report_queue_url = report_queue_url
        self.region_name = region_name
        self.endpoint_url = endpoint_url or None
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "sqs",
                region_name=self.region_name,
                endpoint_url=self.endpoint_url,
            )
        return self._client

    def _send(self, queue_url: str, payload: dict[str, Any], delay_seconds: int = 0) -> str:
        if not queue_url:
            raise ValueError("Target SQS queue URL is not configured")
        kwargs: dict[str, Any] = {
            "QueueUrl": queue_url,
            "MessageBody": json.dumps(payload),
        }
        if delay_seconds > 0:
            kwargs["DelaySeconds"] = min(900, int(delay_seconds))
        resp = self._get_client().send_message(**kwargs)
        return str(resp.get("MessageId", ""))

    def enqueue_ingest(self, payload: dict[str, Any], *, delay_seconds: int = 0) -> str | None:
        return self._send(self.ingest_queue_url, payload, delay_seconds=delay_seconds)

    def enqueue_report(self, payload: dict[str, Any]) -> str | None:
        return self._send(self.report_queue_url, payload)


def set_queue_backend(backend: QueueBackend | None) -> None:
    """Override active QueueBackend (used in tests)."""
    global _custom_queue_backend
    _custom_queue_backend = backend


def get_queue_backend() -> QueueBackend:
    """Return CeleryQueueBackend locally or SQSQueueBackend when QUEUE_BACKEND=sqs."""
    if _custom_queue_backend is not None:
        return _custom_queue_backend
    settings = get_settings()
    if settings.active_queue_backend == "sqs":
        return SQSQueueBackend(
            ingest_queue_url=settings.SQS_QUEUE_URL,
            report_queue_url=settings.SQS_REPORT_QUEUE_URL,
            region_name=settings.AWS_REGION,
            endpoint_url=settings.AWS_ENDPOINT_URL or None,
        )
    return CeleryQueueBackend()
