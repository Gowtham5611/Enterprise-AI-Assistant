"""Document API schemas."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

VisibilityType = Literal["private", "department", "company", "custom_roles"]


class DocumentAccessOut(BaseModel):
    """Explicit role or user access entry."""

    role: str | None = None
    user_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


class DocumentOut(BaseModel):
    """Document metadata response."""

    id: uuid.UUID
    owner_id: uuid.UUID
    owner_email: str | None = None
    filename: str
    mime: str
    size: int
    status: str
    stage: str | None = None
    progress_percent: int = 0
    content_hash: str | None = None
    visibility: VisibilityType
    department: str
    tags: list[str]
    folder: str
    page_count: int
    coverage_report: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    access_entries: list[DocumentAccessOut] = Field(default_factory=list)

    @field_validator("error", mode="before")
    @classmethod
    def _sanitize_error_for_api(cls, value: object) -> str | None:
        if value is None:
            return None
        from app.services.retrieval.embed_limiter import sanitize_provider_error

        return sanitize_provider_error(str(value))

    model_config = {"from_attributes": True}


class DocumentUpdateRequest(BaseModel):
    """Update document metadata or permissions."""

    visibility: VisibilityType | None = None
    department: str | None = Field(default=None, min_length=1, max_length=128)
    tags: list[str] | None = None
    folder: str | None = Field(default=None, min_length=1, max_length=255)
    allowed_roles: list[str] | None = None
    allowed_user_ids: list[uuid.UUID] | None = None


class DocumentPageOut(BaseModel):
    """Extracted page preview."""

    page: int
    section_title: str | None = None
    text: str
    preview_image_key: str | None = None
    page_width: float | None = None
    page_height: float | None = None
    tables: list[dict[str, Any]] = Field(default_factory=list)


class PresignedUploadRequest(BaseModel):
    """Request a short-lived S3 pre-signed PUT URL for direct upload."""

    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(default="application/pdf", max_length=255)
    size_bytes: int = Field(gt=0)
    visibility: VisibilityType = "private"
    department: str | None = None
    folder: str = "/"
    tags: list[str] = Field(default_factory=list)
    allowed_roles: list[str] = Field(default_factory=list)


class PresignedUploadResponse(BaseModel):
    """Pre-signed S3 upload instructions and created document ID."""

    document_id: uuid.UUID
    upload_url: str
    storage_key: str
    expires_in: int
    max_bytes: int
    storage_backend: str


class ConfirmUploadRequest(BaseModel):
    """Confirm completion of a direct S3 upload."""

    document_id: uuid.UUID

