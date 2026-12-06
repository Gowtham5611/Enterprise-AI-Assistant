"""Document API schemas."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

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
    coverage_report: dict[str, int] | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    access_entries: list[DocumentAccessOut] = Field(default_factory=list)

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
