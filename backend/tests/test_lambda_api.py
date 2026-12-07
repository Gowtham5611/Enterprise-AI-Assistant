"""Unit tests for Phase 2 Lambda API, Mangum handler, pre-signed upload, jobs, and health."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.security import create_access_token
from app.db.models import User
from app.db.session import _prepare_db_url_and_args
from app.lambda_handler import handler
from app.services.job_store import LocalJobStore, set_job_store
from app.services.llm.provider import GroqProvider, get_llm_provider
from app.services.queue_backend import set_queue_backend
from app.storage import set_storage_backend
from app.storage.s3 import S3Storage


def test_neon_url_normalization_and_mangum_handler() -> None:
    clean_url, args = _prepare_db_url_and_args(
        "postgresql://user:pass@ep-cool-host.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert clean_url.startswith("postgresql+asyncpg://")
    assert "sslmode" not in clean_url
    assert args.get("ssl") == "require"
    assert callable(handler)


def test_groq_llm_backend_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.llm.provider.get_settings",
        lambda: Settings(LLM_BACKEND="groq", GROQ_API_KEY="gsk-test-dummy"),
    )
    prov = get_llm_provider()
    assert isinstance(prov, GroqProvider)
    assert "groq.com" in prov.endpoint_url


@pytest.mark.asyncio
async def test_health_ready_presigned_upload_confirm_and_jobs(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Health + Ready (including /api prefix for CloudFront /api/* origin routing)
    for path in ("/health", "/ready", "/api/health", "/api/ready"):
        r = await client.get(path)
        assert r.status_code == 200

    emp = seed_test_users["employee"]
    mgr = seed_test_users["manager"]
    emp_hdr = {
        "Authorization": f"Bearer {create_access_token(str(emp.id), emp.role, emp.department)}"
    }
    mgr_hdr = {
        "Authorization": f"Bearer {create_access_token(str(mgr.id), mgr.role, mgr.department)}"
    }

    # Mock S3Storage + SQS mode
    mock_s3_client = MagicMock()
    mock_s3_client.generate_presigned_url.side_effect = [
        "https://s3.ap-south-1.amazonaws.com/b/uploads/file.pdf?sig=put",
        "https://s3.ap-south-1.amazonaws.com/b/reports/r1.pdf?sig=get",
    ]
    mock_s3_client.head_object.return_value = {
        "ContentLength": 2048,
        "ContentType": "application/pdf",
        "ETag": '"etag1"',
    }
    s3_backend = S3Storage(bucket="b", region_name="ap-south-1", client=mock_s3_client)
    set_storage_backend(s3_backend)
    set_job_store(LocalJobStore())
    aws_settings = Settings(
        DEPLOY_MODE="aws",
        STORAGE_BACKEND="s3",
        QUEUE_BACKEND="sqs",
        CACHE_BACKEND="dynamodb",
        S3_BUCKET="b",
        SQS_QUEUE_URL="https://sqs.ap-south-1.amazonaws.com/1/ingest",
        SQS_REPORT_QUEUE_URL="https://sqs.ap-south-1.amazonaws.com/1/report",
        ALLOW_LOCAL_FALLBACKS=True,
    )
    monkeypatch.setattr("app.api.documents.get_settings", lambda: aws_settings)

    try:
        # 1) Pre-signed URL rejects >10 MB in cloud mode
        too_big = await client.post(
            "/api/v1/documents/upload-url",
            headers=emp_hdr,
            json={"filename": "huge.pdf", "content_type": "application/pdf", "size_bytes": 11 * 1024 * 1024},
        )
        assert too_big.status_code == 413

        # 2) Valid pre-signed PUT request
        presign = await client.post(
            "/api/v1/documents/upload-url",
            headers=emp_hdr,
            json={
                "filename": "report.pdf",
                "content_type": "application/pdf",
                "size_bytes": 2048,
                "visibility": "private",
            },
        )
        assert presign.status_code == 201
        pdata = presign.json()
        assert "X-Amz-Signature" in pdata["upload_url"] or "sig=put" in pdata["upload_url"]
        assert pdata["storage_key"].startswith(f"uploads/{emp.id}/")
        doc_id = pdata["document_id"]

        # 3) Another non-admin user cannot confirm upload
        forb = await client.post(
            "/api/v1/documents/confirm",
            headers=mgr_hdr,
            json={"document_id": doc_id},
        )
        assert forb.status_code == 403

        # 4) Owner confirms upload -> marks queued without double-enqueuing in SQS mode
        conf = await client.post(
            "/api/v1/documents/confirm",
            headers=emp_hdr,
            json={"document_id": doc_id},
        )
        assert conf.status_code == 200
        assert conf.json()["status"] == "queued"

        # 5) Poll /jobs/{id} (other user denied, owner allowed)
        job_forb = await client.get(f"/api/v1/jobs/{doc_id}", headers=mgr_hdr)
        assert job_forb.status_code == 403
        job_ok = await client.get(f"/api/v1/jobs/{doc_id}", headers=emp_hdr)
        assert job_ok.status_code == 200
        assert job_ok.json()["status"] == "QUEUED"

        # 6) Async research/agent report via SQS queue
        mock_q = MagicMock()
        mock_q.enqueue_report.return_value = "sqs-rep-1"
        set_queue_backend(mock_q)
        monkeypatch.setattr("app.api.agents.get_settings", lambda: aws_settings, raising=False)
        monkeypatch.setattr("app.config.get_settings", lambda: aws_settings)
        rep = await client.post(
            "/api/v1/agents/run",
            headers=emp_hdr,
            json={"task": "Summarize uploaded report metrics", "stream": False},
        )
        assert rep.status_code == 200
        rep_json = rep.json()
        assert rep_json["status"] == "queued"
        assert rep_json["job_id"]
        mock_q.enqueue_report.assert_called_once()
    finally:
        set_storage_backend(None)
        set_job_store(None)
        set_queue_backend(None)
