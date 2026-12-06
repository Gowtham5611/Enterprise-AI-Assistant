"""User profile update schemas."""

from typing import Any

from pydantic import BaseModel, Field


class UserUpdateMe(BaseModel):
    """Self-service profile and preferences update."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    department: str | None = Field(default=None, min_length=1, max_length=128)
    preferences: dict[str, Any] | None = None
