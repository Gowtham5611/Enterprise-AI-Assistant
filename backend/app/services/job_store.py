"""Async job-status store: in-memory/Postgres locally vs DynamoDB in AWS mode."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_local_jobs: dict[str, dict[str, Any]] = {}
_custom_job_store: JobStatusStore | None = None


class JobStatusStore(ABC):
    """Store and query status for ingestion and report jobs."""

    @abstractmethod
    async def put_job(self, job: dict[str, Any]) -> dict[str, Any]:
        """Create or replace a job status record."""

    @abstractmethod
    async def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        """Update status, stage, progress_percent, result_key, or error on a job."""

    @abstractmethod
    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        """Fetch a job status record by ID."""


class LocalJobStore(JobStatusStore):
    """In-memory job tracker used alongside Postgres in local development/testing."""

    async def put_job(self, job: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        rec = {
            "job_id": str(job["job_id"]),
            "owner_id": str(job.get("owner_id", "")),
            "job_type": str(job.get("job_type", "ingest")),
            "status": str(job.get("status", "QUEUED")),
            "stage": str(job.get("stage", "queued")),
            "progress_percent": int(job.get("progress_percent", 0)),
            "document_id": job.get("document_id"),
            "result_key": job.get("result_key"),
            "result": job.get("result"),
            "error": job.get("error"),
            "created_at": job.get("created_at", now),
            "updated_at": now,
        }
        _local_jobs[rec["job_id"]] = rec
        return dict(rec)

    async def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        rec = _local_jobs.get(str(job_id))
        if rec is None:
            rec = {"job_id": str(job_id), "created_at": datetime.now(UTC).isoformat()}
            _local_jobs[str(job_id)] = rec
        for k, v in fields.items():
            if v is not None:
                rec[k] = v
        rec["updated_at"] = datetime.now(UTC).isoformat()
        return dict(rec)

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        rec = _local_jobs.get(str(job_id))
        return dict(rec) if rec else None


class DynamoDBJobStore(JobStatusStore):
    """DynamoDB `jobs` table store with 7-day automatic TTL cleanup."""

    def __init__(
        self,
        table_name: str,
        region_name: str = "ap-south-1",
        endpoint_url: str | None = None,
        ttl_seconds: int = 7 * 86400,
        client: Any | None = None,
    ) -> None:
        self.table_name = table_name
        self.region_name = region_name
        self.endpoint_url = endpoint_url or None
        self.ttl_seconds = ttl_seconds
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "dynamodb",
                region_name=self.region_name,
                endpoint_url=self.endpoint_url,
            )
        return self._client

    @staticmethod
    def _from_item(item: dict[str, Any]) -> dict[str, Any]:
        import json

        out: dict[str, Any] = {}
        for k, v in item.items():
            if "S" in v:
                if k == "result":
                    try:
                        out[k] = json.loads(v["S"])
                    except Exception:
                        out[k] = v["S"]
                else:
                    out[k] = v["S"]
            elif "N" in v:
                out[k] = int(v["N"])
        return out

    def _put_sync(self, job: dict[str, Any]) -> dict[str, Any]:
        import json

        now = datetime.now(UTC).isoformat()
        ttl = int(time.time()) + self.ttl_seconds
        rec = {
            "job_id": str(job["job_id"]),
            "owner_id": str(job.get("owner_id", "")),
            "job_type": str(job.get("job_type", "ingest")),
            "status": str(job.get("status", "QUEUED")),
            "stage": str(job.get("stage", "queued")),
            "progress_percent": int(job.get("progress_percent", 0)),
            "document_id": str(job.get("document_id") or ""),
            "result_key": str(job.get("result_key") or ""),
            "error": str(job.get("error") or ""),
            "created_at": str(job.get("created_at") or now),
            "updated_at": now,
            "ttl": ttl,
        }
        item: dict[str, dict[str, str]] = {
            "job_id": {"S": rec["job_id"]},
            "owner_id": {"S": rec["owner_id"]},
            "job_type": {"S": rec["job_type"]},
            "status": {"S": rec["status"]},
            "stage": {"S": rec["stage"]},
            "progress_percent": {"N": str(rec["progress_percent"])},
            "created_at": {"S": rec["created_at"]},
            "updated_at": {"S": rec["updated_at"]},
            "ttl": {"N": str(ttl)},
        }
        if rec["document_id"]:
            item["document_id"] = {"S": rec["document_id"]}
        if rec["result_key"]:
            item["result_key"] = {"S": rec["result_key"]}
        if rec["error"]:
            item["error"] = {"S": rec["error"]}
        if job.get("result") is not None:
            item["result"] = {"S": json.dumps(job["result"])}

        self._get_client().put_item(TableName=self.table_name, Item=item)
        return rec

    async def put_job(self, job: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(self._put_sync, job)

    def _update_sync(self, job_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        import json

        updates: dict[str, Any] = {k: v for k, v in fields.items() if v is not None}
        updates["updated_at"] = datetime.now(UTC).isoformat()
        updates["ttl"] = int(time.time()) + self.ttl_seconds

        set_parts: list[str] = []
        names: dict[str, str] = {}
        values: dict[str, dict[str, str]] = {}
        for idx, (k, v) in enumerate(updates.items()):
            nk = f"#k{idx}"
            nv = f":v{idx}"
            names[nk] = k
            if k in {"progress_percent", "ttl", "chunks_done", "chunks_total"}:
                values[nv] = {"N": str(int(v))}
            elif k == "result":
                values[nv] = {"S": json.dumps(v)}
            else:
                values[nv] = {"S": str(v)}
            set_parts.append(f"{nk} = {nv}")

        resp = self._get_client().update_item(
            TableName=self.table_name,
            Key={"job_id": {"S": str(job_id)}},
            UpdateExpression="SET " + ", ".join(set_parts),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
        attrs = resp.get("Attributes")
        return self._from_item(attrs) if attrs else None

    async def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._update_sync, job_id, fields)

    def _get_sync(self, job_id: str) -> dict[str, Any] | None:
        resp = self._get_client().get_item(
            TableName=self.table_name,
            Key={"job_id": {"S": str(job_id)}},
        )
        item = resp.get("Item")
        return self._from_item(item) if item else None

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get_sync, job_id)


def set_job_store(store: JobStatusStore | None) -> None:
    """Override the active JobStatusStore (used in tests)."""
    global _custom_job_store
    _custom_job_store = store


def get_job_store() -> JobStatusStore:
    """Return LocalJobStore locally or DynamoDBJobStore in AWS mode."""
    if _custom_job_store is not None:
        return _custom_job_store
    settings = get_settings()
    if settings.is_aws_mode or settings.active_cache_backend == "dynamodb":
        return DynamoDBJobStore(
            table_name=settings.DYNAMODB_JOBS_TABLE,
            region_name=settings.AWS_REGION,
            endpoint_url=settings.AWS_ENDPOINT_URL or None,
        )
    return LocalJobStore()
