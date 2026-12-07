"""Async job status endpoint backed by LocalJobStore (local) or DynamoDB (AWS)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import User
from app.deps import get_current_user
from app.services.job_store import get_job_store
from app.storage import S3Storage, get_storage_backend

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobStatusOut(BaseModel):
    """Status response for ingestion or report generation jobs."""

    job_id: str
    owner_id: str = ""
    job_type: str = "ingest"
    status: str
    stage: str = ""
    progress_percent: int = 0
    document_id: str | None = None
    result_key: str | None = None
    download_url: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    updated_at: str | None = None


@router.get("/{job_id}", response_model=JobStatusOut)
async def get_job_status(
    job_id: str,
    current_user: User = Depends(get_current_user),
) -> JobStatusOut:
    """Poll status for an ingestion or report job (stored in DynamoDB in AWS mode)."""
    job = await get_job_store().get_job(job_id)
    if job is None:
        raise NotFoundError("Job not found")
    owner = str(job.get("owner_id") or "")
    if owner and owner != str(current_user.id) and current_user.role != "admin":
        raise ForbiddenError("You do not have permission to view this job")

    download_url: str | None = None
    result_key = job.get("result_key")
    if result_key and str(job.get("status", "")).upper() == "READY":
        backend = get_storage_backend()
        if isinstance(backend, S3Storage):
            try:
                download_url = backend.generate_presigned_get_url(str(result_key), expires_in=300)
            except Exception:
                download_url = None

    return JobStatusOut(
        job_id=str(job["job_id"]),
        owner_id=owner,
        job_type=str(job.get("job_type") or "ingest"),
        status=str(job.get("status") or "QUEUED"),
        stage=str(job.get("stage") or ""),
        progress_percent=int(job.get("progress_percent") or 0),
        document_id=str(job["document_id"]) if job.get("document_id") else None,
        result_key=str(result_key) if result_key else None,
        download_url=download_url,
        result=job.get("result") if isinstance(job.get("result"), dict) else None,
        error=str(job["error"]) if job.get("error") else None,
        updated_at=str(job["updated_at"]) if job.get("updated_at") else None,
    )
