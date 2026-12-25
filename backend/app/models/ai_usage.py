"""AI call records.

``AiUsageEvent`` is the content-free ledger, one row per outbound provider
attempt. ``AiUsagePayload`` keeps what was sent to and returned by the provider
for a limited time (``AI_PAYLOAD_RETENTION_DAYS``), in its own table so the
ledger stays free of content and Grafana never gets read access to it.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AiUsageEvent(Base):
    __tablename__ = "ai_usage_events"
    __table_args__ = (
        Index("ix_ai_usage_teacher_started", "teacher_id", "started_at"),
        Index("ix_ai_usage_started", "started_at"),
        Index("ix_ai_usage_course_started", "course_id", "started_at"),
        Index("ix_ai_usage_topic_started", "topic_id", "started_at"),
        CheckConstraint("status IN ('pending', 'success', 'failed')", name="status"),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    teacher_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(16), nullable=False)
    task: Mapped[str] = mapped_column(String(80), nullable=False)
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    credential_source: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    http_status: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    total_tokens: Mapped[int | None] = mapped_column(BigInteger)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 10))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    # Our own reason code (e.g. ``http_429``, ``timeout``, ``schema_validation``);
    # provider error text is never stored.
    error_reason: Mapped[str | None] = mapped_column(String(64))
    course_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.id", ondelete="SET NULL")
    )
    # The activity the call served; NULL once the activity is deleted. Which
    # student conversation a call served is not recorded.
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="SET NULL")
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # From the OpenRouter response body.
    provider_request_id: Mapped[str | None] = mapped_column(String(200))
    actual_model: Mapped[str | None] = mapped_column(String(200))
    provider_name: Mapped[str | None] = mapped_column(String(100))
    finish_reason: Mapped[str | None] = mapped_column(String(32))
    reasoning_tokens: Mapped[int | None] = mapped_column(BigInteger)
    cached_tokens: Mapped[int | None] = mapped_column(BigInteger)


class AiUsagePayload(Base):
    """Raw request and response of one attempt, deleted after the retention period."""

    __tablename__ = "ai_usage_payloads"
    __table_args__ = (
        Index("ix_ai_usage_payloads_created", "created_at"),
        Index("ix_ai_usage_payloads_topic_id", "topic_id"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ai_usage_events.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # The event's activity. Deleting the activity deletes the payload at once
    # (it holds the activity's content), while the event only loses its link.
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE")
    )
    # The JSON body sent to the provider (never the Authorization header).
    request_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # The provider's response body, truncated; NULL when none arrived.
    response_text: Mapped[str | None] = mapped_column(Text)
    response_truncated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
