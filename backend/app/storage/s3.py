"""Amazon S3 storage backend implementation using boto3 (IAM role or LocalStack endpoint)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.logging import get_logger
from app.storage.base import PRESIGNED_ALLOWED_EXTENSIONS, StorageBackend

logger = get_logger(__name__)


class S3Storage(StorageBackend):
    """Store documents and reports in S3 using IAM role credentials or LocalStack."""

    def __init__(
        self,
        bucket: str,
        region_name: str = "ap-south-1",
        endpoint_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        if not bucket:
            raise ValueError("S3_BUCKET must be configured when STORAGE_BACKEND=s3")
        self.bucket = bucket
        self.region_name = region_name
        self.endpoint_url = endpoint_url or None
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3
            from botocore.config import Config

            # Signature v4 ensures compatibility across ap-south-1 and LocalStack.
            self._client = boto3.client(
                "s3",
                region_name=self.region_name,
                endpoint_url=self.endpoint_url,
                config=Config(signature_version="s3v4"),
            )
        return self._client

    @staticmethod
    def validate_key_extension(key: str) -> str:
        """Verify that object key uses an allowed extension for direct pre-signed upload."""
        ext = Path(key).suffix.lower()
        if ext not in PRESIGNED_ALLOWED_EXTENSIONS:
            allowed = ", ".join(sorted(PRESIGNED_ALLOWED_EXTENSIONS))
            raise ValueError(f"Unsupported file extension '{ext}'. Allowed: {allowed}")
        return ext

    def upload_bytes(self, key: str, data: bytes, content_type: str) -> str:
        self._get_client().put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type or "application/octet-stream",
            ServerSideEncryption="AES256",
        )
        return key

    def download_bytes(self, key: str) -> bytes:
        resp = self._get_client().get_object(Bucket=self.bucket, Key=key)
        body = resp["Body"]
        try:
            return body.read()
        finally:
            body.close()

    def delete_object(self, key: str) -> None:
        try:
            self._get_client().delete_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            logger.warning("s3_delete_warning", bucket=self.bucket, key=key, error=str(exc))

    def head_object(self, key: str) -> dict[str, Any]:
        resp = self._get_client().head_object(Bucket=self.bucket, Key=key)
        return {
            "size": int(resp.get("ContentLength", 0) or 0),
            "content_type": str(resp.get("ContentType", "application/octet-stream")),
            "etag": str(resp.get("ETag", "")).strip('"'),
        }

    def generate_presigned_put_url(
        self,
        key: str,
        content_type: str,
        max_bytes: int,
        expires_in: int = 300,
    ) -> str:
        self.validate_key_extension(key)
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        return str(
            self._get_client().generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": key,
                    "ContentType": content_type or "application/octet-stream",
                },
                ExpiresIn=min(max(int(expires_in), 60), 300),
            )
        )

    def generate_presigned_get_url(self, key: str, expires_in: int = 300) -> str:
        return str(
            self._get_client().generate_presigned_url(
                ClientMethod="get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=min(max(int(expires_in), 60), 3600),
            )
        )
