"""Authentication request and response schemas."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, EmailStr, Field

RoleType = Literal["admin", "manager", "employee", "viewer"]
UserStatusType = Literal["pending", "active", "disabled"]
RegistrationModeType = Literal["invite", "approval", "open"]


class RegisterRequest(BaseModel):
    """User self-registration payload."""

    email: EmailStr
    name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=10, max_length=128)
    department: str = Field(default="General", min_length=1, max_length=128)
    terms_accepted: bool = True
    website: str = Field(
        default="",
        max_length=255,
        validation_alias=AliasChoices("website", "honeypot"),
    )


class LoginRequest(BaseModel):
    """Email and password login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    portal: Literal["user", "admin"] = "user"


class RefreshRequest(BaseModel):
    """Refresh token exchange payload."""

    refresh_token: str


class LogoutRequest(BaseModel):
    """Optional refresh token to revoke on logout."""

    refresh_token: str | None = None


class TokenResponse(BaseModel):
    """Access + refresh JWT pair."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    """Public user representation."""

    id: uuid.UUID
    email: EmailStr
    name: str
    role: RoleType
    department: str
    status: UserStatusType = "active"
    requested_department: str | None = None
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    quota_max_documents: int | None = None
    quota_max_storage_mb: int | None = None
    quota_daily_chat_messages: int | None = None
    quota_daily_image_analyses: int | None = None
    quota_daily_research_jobs: int | None = None
    is_active: bool
    preferences: dict[str, object] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    """Auth response containing tokens and user profile."""

    tokens: TokenResponse
    user: UserOut
    status: Literal["active"] = "active"
    message: str = "Authenticated"


class RegisterPendingResponse(BaseModel):
    """Generic response when registration enters administrator approval queue."""

    status: Literal["pending"] = "pending"
    message: str = "Request received. An administrator will review your request."
