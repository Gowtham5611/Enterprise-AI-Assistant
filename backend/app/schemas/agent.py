"""Schemas for multi-agent runs and research endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AgentRunRequest(BaseModel):
    """Trigger a multi-agent LangGraph run."""

    task: str = Field(min_length=3, max_length=4000)
    document_ids: list[uuid.UUID] = Field(default_factory=list)
    stream: bool = False


class AgentRunOut(BaseModel):
    """Agent run trace and result."""

    id: uuid.UUID
    user_id: uuid.UUID
    agent_type: str
    task: str
    status: str
    steps: list[dict[str, Any]] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None
    job_id: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ResearchActionRequest(BaseModel):
    """Request for /research/compare, /summarize, or /report."""

    document_ids: list[uuid.UUID] = Field(default_factory=list)
    topic: str | None = Field(default=None, max_length=2000)
    stream: bool = False
