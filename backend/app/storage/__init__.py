"""Storage backend factory switching between LocalStorage and S3Storage."""

from __future__ import annotations

from app.config import get_settings
from app.storage.base import PRESIGNED_ALLOWED_EXTENSIONS, StorageBackend
from app.storage.local import LOCAL_STORAGE_DIR, LocalStorage
from app.storage.s3 import S3Storage

_custom_storage: StorageBackend | None = None


def set_storage_backend(backend: StorageBackend | None) -> None:
    """Override the active StorageBackend (intended for unit/integration tests)."""
    global _custom_storage
    _custom_storage = backend


def get_storage_backend() -> StorageBackend:
    """Return LocalStorage or S3Storage according to active settings."""
    if _custom_storage is not None:
        return _custom_storage
    settings = get_settings()
    if settings.active_storage_backend == "s3":
        return S3Storage(
            bucket=settings.S3_BUCKET,
            region_name=settings.AWS_REGION,
            endpoint_url=settings.AWS_ENDPOINT_URL or None,
        )
    return LocalStorage()


__all__ = [
    "LOCAL_STORAGE_DIR",
    "PRESIGNED_ALLOWED_EXTENSIONS",
    "LocalStorage",
    "S3Storage",
    "StorageBackend",
    "get_storage_backend",
    "set_storage_backend",
]
