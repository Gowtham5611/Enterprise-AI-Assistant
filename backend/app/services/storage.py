"""MinIO (S3-compatible) object storage client wrapper."""

import io
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger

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


def upload_bytes(key: str, data: bytes, content_type: str) -> str:
    """Upload raw bytes to MinIO under the given object key."""
    settings = get_settings()
    if settings.MINIO_ENDPOINT == "local":
        if not settings.ALLOW_LOCAL_FALLBACKS and settings.ENVIRONMENT.lower() == "production":
            raise RuntimeError("Local storage fallback is disabled in production.")
        dest = LOCAL_STORAGE_DIR / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return key
    bucket = ensure_bucket()
    client = get_minio_client()
    client.put_object(
        bucket,
        key,
        io.BytesIO(data),
        length=len(data),
        content_type=content_type,
    )
    return key


def download_bytes(key: str) -> bytes:
    """Download object bytes from MinIO."""
    settings = get_settings()
    if settings.MINIO_ENDPOINT == "local":
        if not settings.ALLOW_LOCAL_FALLBACKS and settings.ENVIRONMENT.lower() == "production":
            raise RuntimeError("Local storage fallback is disabled in production.")
        return (LOCAL_STORAGE_DIR / key).read_bytes()
    client = get_minio_client()
    response = client.get_object(settings.MINIO_BUCKET, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def delete_object(key: str) -> None:
    """Delete an object from MinIO if it exists."""
    settings = get_settings()
    if settings.MINIO_ENDPOINT == "local":
        if not settings.ALLOW_LOCAL_FALLBACKS and settings.ENVIRONMENT.lower() == "production":
            raise RuntimeError("Local storage fallback is disabled in production.")
        target = LOCAL_STORAGE_DIR / key
        if target.exists():
            target.unlink()
        return
    client = get_minio_client()
    try:
        client.remove_object(settings.MINIO_BUCKET, key)
    except Exception as exc:
        logger.warning("minio_delete_warning", key=key, error=str(exc))
