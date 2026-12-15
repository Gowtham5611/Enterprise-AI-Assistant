"""AWS Lambda S3 ObjectCreated trigger -> validates file & enqueues SQS ingest job (no DB)."""

from __future__ import annotations

import json
import os
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

import boto3

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
}
MAX_FILE_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
_sqs_client: Any = None


def _get_sqs_client() -> Any:
    global _sqs_client
    if _sqs_client is None:
        _sqs_client = boto3.client(
            "sqs",
            region_name=os.getenv("AWS_REGION", "ap-south-1"),
            endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
        )
    return _sqs_client


def _extract_document_id(key: str) -> str:
    """Extract UUID from `uploads/<owner_id>/<doc_id>/<filename>`, or derive deterministic UUID."""
    parts = [p for p in key.split("/") if p]
    if len(parts) >= 4 and parts[0] == "uploads":
        try:
            return str(uuid.UUID(parts[2]))
        except ValueError:
            pass
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def _infer_content_type(ext: str) -> str:
    mapping = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".txt": "text/plain",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    return mapping.get(ext, "application/octet-stream")


def handler(
    event: dict[str, Any], _context: Any = None, *, sqs_client: Any = None
) -> dict[str, Any]:
    """Validate S3 ObjectCreated event under `uploads/` and send an SQS ingestion message."""
    queue_url = os.getenv("SQS_QUEUE_URL", "")
    if not queue_url:
        raise RuntimeError("SQS_QUEUE_URL environment variable is required")

    client = sqs_client or _get_sqs_client()
    sent: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []

    for record in event.get("Records", []):
        s3_info = record.get("s3", {})
        bucket = str(s3_info.get("bucket", {}).get("name") or "")
        raw_key = str(s3_info.get("object", {}).get("key") or "")
        key = urllib.parse.unquote_plus(raw_key)
        size = int(s3_info.get("object", {}).get("size") or 0)

        if not key.startswith("uploads/") or key.startswith("uploads/chat/"):
            skipped.append({"key": key, "reason": "outside document uploads/ prefix"})
            continue

        ext = Path(key).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            print(json.dumps({"level": "WARN", "event": "ingest_trigger_invalid_ext", "key": key}))
            skipped.append({"key": key, "reason": f"unsupported extension {ext}"})
            continue

        if size <= 0 or size > MAX_FILE_BYTES:
            print(
                json.dumps(
                    {
                        "level": "WARN",
                        "event": "ingest_trigger_invalid_size",
                        "key": key,
                        "size": size,
                    }
                )
            )
            skipped.append({"key": key, "reason": f"invalid size {size}"})
            continue

        document_id = _extract_document_id(key)
        payload = {
            "document_id": document_id,
            "bucket": bucket,
            "key": key,
            "size": size,
            "content_type": _infer_content_type(ext),
        }
        client.send_message(QueueUrl=queue_url, MessageBody=json.dumps(payload))
        sent.append({"document_id": document_id, "key": key})
        print(
            json.dumps(
                {
                    "level": "INFO",
                    "event": "ingest_trigger_enqueued",
                    "document_id": document_id,
                    "key": key,
                }
            )
        )

    return {"sent": sent, "skipped": skipped}
