"""Compatibility shim delegating storage operations to app.storage factory."""

from __future__ import annotations

from typing import Any

from app.storage import get_storage_backend
from app.storage.local import LOCAL_STORAGE_DIR, ensure_bucket, get_minio_client


def upload_bytes(key: str, data: bytes, content_type: str) -> str:
    """Upload raw bytes to the configured storage backend."""
    return get_storage_backend().upload_bytes(key, data, content_type)


def download_bytes(key: str) -> bytes:
    """Download object bytes from the configured storage backend."""
    return get_storage_backend().download_bytes(key)


def delete_object(key: str) -> None:
    """Delete an object from the configured storage backend."""
    get_storage_backend().delete_object(key)


def head_object(key: str) -> dict[str, Any]:
    """Fetch object size and metadata from the configured storage backend."""
    return get_storage_backend().head_object(key)


__all__ = [
    "LOCAL_STORAGE_DIR",
    "delete_object",
    "download_bytes",
    "ensure_bucket",
    "get_minio_client",
    "head_object",
    "upload_bytes",
]
