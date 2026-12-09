"""Authentication request and response schemas."""

import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

RoleType = Literal["admin", "manager", "employee", "viewer"]


class RegisterRequest(BaseModel):
    """User self-registration payload."""

    email: EmailStr
    name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    department: str = Field(default="General", min_length=1, max_length=128)


class LoginRequest(BaseModel):
    """Email and password login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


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
    is_active: bool
    preferences: dict[str, object] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    """Auth response containing tokens and user profile."""

    tokens: TokenResponse
    user: UserOut
