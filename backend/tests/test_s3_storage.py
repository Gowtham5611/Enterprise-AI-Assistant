"""Unit tests for Phase 1 storage abstraction (LocalStorage, S3Storage, factory)."""

from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest

from app.config import Settings
from app.storage import get_storage_backend, set_storage_backend
from app.storage.local import LocalStorage
from app.storage.s3 import S3Storage


def test_storage_factory_defaults_to_local(monkeypatch: pytest.MonkeyPatch) -> None:
    set_storage_backend(None)
    monkeypatch.setattr(
        "app.storage.get_settings",
        lambda: Settings(STORAGE_BACKEND="local", DEPLOY_MODE="local"),
    )
    backend = get_storage_backend()
    assert isinstance(backend, LocalStorage)


def test_storage_factory_selects_s3(monkeypatch: pytest.MonkeyPatch) -> None:
    set_storage_backend(None)
    monkeypatch.setattr(
        "app.storage.get_settings",
        lambda: Settings(
            STORAGE_BACKEND="s3",
            DEPLOY_MODE="aws",
            S3_BUCKET="unit-test-bucket",
            AWS_REGION="ap-south-1",
        ),
    )
    backend = get_storage_backend()
    assert isinstance(backend, S3Storage)
    assert backend.bucket == "unit-test-bucket"


def test_s3_storage_operations_and_presigned_urls() -> None:
    mock_client = MagicMock()
    mock_client.get_object.return_value = {"Body": io.BytesIO(b"hello world")}
    mock_client.head_object.return_value = {
        "ContentLength": 11,
        "ContentType": "application/pdf",
        "ETag": '"abc123"',
    }
    mock_client.generate_presigned_url.side_effect = [
        "https://s3.ap-south-1.amazonaws.com/bucket/uploads/doc.pdf?X-Amz-Signature=put",
        "https://s3.ap-south-1.amazonaws.com/bucket/uploads/doc.pdf?X-Amz-Signature=get",
    ]

    s3 = S3Storage(bucket="my-bucket", region_name="ap-south-1", client=mock_client)
    key = s3.upload_bytes("uploads/doc.pdf", b"hello world", "application/pdf")
    assert key == "uploads/doc.pdf"
    mock_client.put_object.assert_called_once()
    assert mock_client.put_object.call_args.kwargs["ServerSideEncryption"] == "AES256"

    assert s3.download_bytes("uploads/doc.pdf") == b"hello world"
    meta = s3.head_object("uploads/doc.pdf")
    assert meta["size"] == 11
    assert meta["etag"] == "abc123"

    put_url = s3.generate_presigned_put_url(
        "uploads/doc.pdf",
        content_type="application/pdf",
        max_bytes=1024,
        expires_in=300,
    )
    assert "X-Amz-Signature=put" in put_url

    get_url = s3.generate_presigned_get_url("uploads/doc.pdf", expires_in=300)
    assert "X-Amz-Signature=get" in get_url

    with pytest.raises(ValueError, match="Unsupported file extension"):
        s3.generate_presigned_put_url(
            "uploads/malware.exe",
            content_type="application/octet-stream",
            max_bytes=1024,
        )

    s3.delete_object("uploads/doc.pdf")
    mock_client.delete_object.assert_called_once_with(Bucket="my-bucket", Key="uploads/doc.pdf")
