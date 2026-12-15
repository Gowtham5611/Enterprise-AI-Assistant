"""Storage backend abstract interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

PRESIGNED_ALLOWED_EXTENSIONS = {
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


class StorageBackend(ABC):
    """Abstract object storage interface for local/MinIO and AWS S3."""

    @abstractmethod
    def upload_bytes(self, key: str, data: bytes, content_type: str) -> str:
        """Store object bytes under `key` and return the stored key."""

    @abstractmethod
    def download_bytes(self, key: str) -> bytes:
        """Download object bytes by `key`."""

    @abstractmethod
    def delete_object(self, key: str) -> None:
        """Delete object by `key` if it exists."""

    def head_object(self, key: str) -> dict[str, Any]:
        """Return object metadata (`size`, `content_type`) or raise if missing."""
        data = self.download_bytes(key)
        return {"size": len(data), "content_type": "application/octet-stream"}

    def generate_presigned_put_url(
        self,
        key: str,
        content_type: str,
        max_bytes: int,
        expires_in: int = 300,
    ) -> str:
        """Generate a pre-signed PUT URL (supported by S3 storage)."""
        raise NotImplementedError("Pre-signed PUT URLs require STORAGE_BACKEND=s3")

    def generate_presigned_get_url(self, key: str, expires_in: int = 300) -> str:
        """Generate a pre-signed GET URL (supported by S3 storage)."""
        raise NotImplementedError("Pre-signed GET URLs require STORAGE_BACKEND=s3")
