"""Shapes for the student's side lookup chat (#309)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.enums import MessageSender

LOOKUP_QUESTION_MAX = 1000
LOOKUP_QUOTE_MAX = 500


class LookupMessageItem(BaseModel):
    message_id: UUID
    sender: MessageSender = Field(description="ai | student")
    content: str
    quote: str | None = Field(
        default=None,
        description="Dialogue text the student highlighted; only on student questions.",
    )
    created_at: datetime


class LookupHistoryResponse(BaseModel):
    messages: list[LookupMessageItem]
    remaining: int = Field(description="Questions this dialogue may still ask.")
    can_ask: bool = Field(
        description="False once the dialogue has ended or the limit is spent."
    )


class LookupRequest(BaseModel):
    content: str = Field(max_length=LOOKUP_QUESTION_MAX)
    quote: str | None = Field(default=None, max_length=LOOKUP_QUOTE_MAX)
    request_id: UUID

    @field_validator("content")
    @classmethod
    def content_is_present(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("content is empty")
        return cleaned

    @field_validator("quote")
    @classmethod
    def quote_or_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class LookupResponse(BaseModel):
    question: LookupMessageItem
    answer: LookupMessageItem
    remaining: int
