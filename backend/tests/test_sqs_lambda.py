"""Unit tests for Phase 3 Lambdas (ingest_trigger, ingest_worker, report_worker) and SQS."""

from __future__ import annotations

import importlib.util
import json
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.job_store import LocalJobStore, set_job_store
from app.storage import set_storage_backend
from app.storage.s3 import S3Storage
from app.workers.sqs_consumer import poll_once

ROOT_DIR = Path(__file__).resolve().parents[2]


def _load_lambda_handler(rel_path: str) -> Any:
    full = ROOT_DIR / rel_path
    spec = importlib.util.spec_from_file_location(rel_path.replace("/", "_"), full)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.handler


ingest_trigger_handler = _load_lambda_handler("lambda/ingest_trigger/handler.py")
ingest_worker_handler = _load_lambda_handler("lambda/ingest_worker/handler.py")
report_worker_handler = _load_lambda_handler("lambda/report_worker/handler.py")


def test_ingest_trigger_validates_and_sends_sqs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SQS_QUEUE_URL", "https://sqs.ap-south-1.amazonaws.com/1/ingest")
    mock_sqs = MagicMock()
    doc_uuid = str(uuid.uuid4())
    user_uuid = str(uuid.uuid4())

    event = {
        "Records": [
            # Valid PDF under uploads/
            {
                "s3": {
                    "bucket": {"name": "my-rag-bucket"},
                    "object": {"key": f"uploads/{user_uuid}/{doc_uuid}/Annual+Report.pdf", "size": 4096},
                }
            },
            # Unsupported extension -> skipped cleanly
            {
                "s3": {
                    "bucket": {"name": "my-rag-bucket"},
                    "object": {"key": f"uploads/{user_uuid}/{doc_uuid}/bad.exe", "size": 100},
                }
            },
            # Empty file -> skipped
            {
                "s3": {
                    "bucket": {"name": "my-rag-bucket"},
                    "object": {"key": f"uploads/{user_uuid}/{doc_uuid}/empty.txt", "size": 0},
                }
            },
            # Wrong prefix (e.g. site/ or reports/) -> ignored
            {
                "s3": {
                    "bucket": {"name": "my-rag-bucket"},
                    "object": {"key": "reports/r1/report.pdf", "size": 512},
                }
            },
        ]
    }

    res = ingest_trigger_handler(event, None, sqs_client=mock_sqs)
    assert len(res["sent"]) == 1
    assert res["sent"][0]["document_id"] == doc_uuid
    assert len(res["skipped"]) == 3

    mock_sqs.send_message.assert_called_once()
    sent_body = json.loads(mock_sqs.send_message.call_args.kwargs["MessageBody"])
    assert sent_body["document_id"] == doc_uuid
    assert sent_body["bucket"] == "my-rag-bucket"
    assert sent_body["key"].endswith("Annual Report.pdf")
    assert sent_body["content_type"] == "application/pdf"


def test_ingest_worker_handles_success_and_partial_batch_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_job_store(LocalJobStore())
    try:
        doc_ok = str(uuid.uuid4())
        doc_bad = str(uuid.uuid4())

        async def _fake_ingest(doc_id: str, *, force: bool = False) -> None:
            if doc_id == doc_bad:
                raise RuntimeError("corrupt file")

        monkeypatch.setattr("app.services.ingestion.pipeline.ingest_document", _fake_ingest)

        event = {
            "Records": [
                {"messageId": "m-ok", "body": json.dumps({"document_id": doc_ok})},
                {"messageId": "m-bad", "body": json.dumps({"document_id": doc_bad})},
            ]
        }
        out = ingest_worker_handler(event, None)
        assert out == {"batchItemFailures": [{"itemIdentifier": "m-bad"}]}
    finally:
        set_job_store(None)


def test_report_worker_uploads_pdf_and_updates_job_store(monkeypatch: pytest.MonkeyPatch) -> None:
    set_job_store(LocalJobStore())
    mock_s3 = MagicMock()
    set_storage_backend(S3Storage(bucket="b", client=mock_s3))
    try:
        job_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        fake_user = MagicMock()
        fake_user.id = uuid.UUID(user_id)

        fake_run = MagicMock()
        fake_run.result = {"title": "Exec Summary", "markdown": "# Report\n\nRevenue grew 25%."}

        class _FakeExecRes:
            def scalar_one_or_none(self):
                return fake_user

        class _FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def execute(self, *args, **kwargs):
                return _FakeExecRes()

        monkeypatch.setattr("app.db.session.get_session_factory", lambda: _FakeSession)
        monkeypatch.setattr(
            "app.services.agents.graph.execute_agent_run",
            AsyncMock(return_value=fake_run),
        )

        event = {
            "Records": [
                {
                    "messageId": "rep-m1",
                    "body": json.dumps({"job_id": job_id, "user_id": user_id, "task": "Summarize"}),
                }
            ]
        }
        out = report_worker_handler(event, None)
        assert out == {"batchItemFailures": []}
        mock_s3.put_object.assert_called_once()
        assert f"reports/{user_id}/{job_id}/report.pdf" == mock_s3.put_object.call_args.kwargs["Key"]
    finally:
        set_storage_backend(None)
        set_job_store(None)


def test_sqs_consumer_poll_once_deletes_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    set_job_store(LocalJobStore())
    mock_sqs = MagicMock()
    mock_sqs.receive_message.return_value = {
        "Messages": [
            {"ReceiptHandle": "rh-1", "Body": json.dumps({"document_id": str(uuid.uuid4())})}
        ]
    }
    monkeypatch.setattr("app.workers.sqs_consumer.ingest_document", AsyncMock(return_value=None))
    try:
        count = poll_once("https://sqs.ap-south-1.amazonaws.com/1/q", sqs_client=mock_sqs, wait_seconds=1)
        assert count == 1
        mock_sqs.delete_message.assert_called_once()
    finally:
        set_job_store(None)
