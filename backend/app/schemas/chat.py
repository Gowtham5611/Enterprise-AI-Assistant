"""Chat, conversation, and feedback schemas."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Chat completion request."""

    question: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    auto_agent: bool = True
    detail_mode: Literal["concise", "detailed"] = "concise"
    mode: Literal["concise", "detailed"] | None = None

    @property
    def effective_mode(self) -> Literal["concise", "detailed"]:
        return self.mode or self.detail_mode


class CitationOut(BaseModel):
    """Source citation metadata."""

    document_id: str
    filename: str
    page: int
    section_title: str | None = None
    snippet: str
    score: float


class MessageOut(BaseModel):
    """Message in a conversation."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    debug_info: dict[str, Any] | None = None
    tokens: int
    latency_ms: int
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    """Conversation summary."""

    id: uuid.UUID
    title: str
    summary: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetailOut(ConversationOut):
    """Conversation with ordered messages."""

    messages: list[MessageOut] = Field(default_factory=list)


class ConversationRenameRequest(BaseModel):
    """Rename a conversation."""

    title: str = Field(min_length=1, max_length=255)


class FeedbackCreateRequest(BaseModel):
    """Submit thumbs up/down feedback on an assistant message."""

    message_id: uuid.UUID
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=2000)


class FeedbackOut(BaseModel):
    """Feedback record."""

    id: uuid.UUID
    message_id: uuid.UUID
    user_id: uuid.UUID
    rating: str
    comment: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
