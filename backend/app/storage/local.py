"""Local filesystem and MinIO storage backend implementation."""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger
from app.storage.base import StorageBackend

logger = get_logger(__name__)
LOCAL_STORAGE_DIR = Path(__file__).resolve().parents[2] / ".local_storage"


@lru_cache
def get_minio_client() -> Any:
    """Return a cached MinIO client."""
    from minio import Minio

    settings = get_settings()
    return Minio(
        settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=settings.MINIO_SECURE,
    )


def ensure_bucket(bucket_name: str | None = None) -> str:
    """Ensure the target MinIO bucket exists and return its name."""
    settings = get_settings()
    bucket = bucket_name or settings.MINIO_BUCKET
    client = get_minio_client()
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)
        logger.info("minio_bucket_created", bucket=bucket)
    return bucket


class LocalStorage(StorageBackend):
    """Store objects on local disk (MINIO_ENDPOINT=local) or MinIO."""

    def _is_disk(self) -> bool:
        settings = get_settings()
        if settings.MINIO_ENDPOINT == "local":
            if not settings.ALLOW_LOCAL_FALLBACKS and settings.ENVIRONMENT.lower() == "production":
                raise RuntimeError("Local storage fallback is disabled in production.")
            return True
        return False

    def upload_bytes(self, key: str, data: bytes, content_type: str) -> str:
        if self._is_disk():
            dest = LOCAL_STORAGE_DIR / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return key
        bucket = ensure_bucket()
        get_minio_client().put_object(
            bucket,
            key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return key

    def download_bytes(self, key: str) -> bytes:
        if self._is_disk():
            return (LOCAL_STORAGE_DIR / key).read_bytes()
        settings = get_settings()
        response = get_minio_client().get_object(settings.MINIO_BUCKET, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def head_object(self, key: str) -> dict[str, Any]:
        if self._is_disk():
            path = LOCAL_STORAGE_DIR / key
            return {"size": path.stat().st_size, "content_type": "application/octet-stream"}
        settings = get_settings()
        stat = get_minio_client().stat_object(settings.MINIO_BUCKET, key)
        return {
            "size": int(getattr(stat, "size", 0) or 0),
            "content_type": getattr(stat, "content_type", "application/octet-stream"),
        }

    def delete_object(self, key: str) -> None:
        if self._is_disk():
            target = LOCAL_STORAGE_DIR / key
            if target.exists():
                target.unlink()
            return
        settings = get_settings()
        try:
            get_minio_client().remove_object(settings.MINIO_BUCKET, key)
        except Exception as exc:
            logger.warning("minio_delete_warning", key=key, error=str(exc))
