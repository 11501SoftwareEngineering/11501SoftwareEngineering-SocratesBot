"""Storage for the student's side lookup chat (#309)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import MessageSender
from app.models.lookup_message import LookupMessage


async def list_lookups(db: AsyncSession, session_id: UUID) -> list[LookupMessage]:
    """All lookup messages of one dialogue, oldest first."""
    return list(
        await db.scalars(
            select(LookupMessage)
            .where(LookupMessage.session_id == session_id)
            .order_by(LookupMessage.created_at, LookupMessage.id)
        )
    )


async def save_lookup(
    db: AsyncSession,
    *,
    session_id: UUID,
    question: str,
    quote: str | None,
    request_id: UUID,
    answer: str,
    prompt_stage: str,
    prompt_version: str,
    model_id: str,
) -> tuple[LookupMessage, LookupMessage]:
    """Store one question and its answer in the current transaction."""
    now = datetime.now(UTC)
    asked = LookupMessage(
        session_id=session_id,
        sender=MessageSender.STUDENT,
        content=question,
        quote=quote,
        request_id=request_id,
        created_at=now,
    )
    answered = LookupMessage(
        session_id=session_id,
        sender=MessageSender.AI,
        content=answer,
        generation_meta={
            "prompt_stage": prompt_stage,
            "prompt_version": prompt_version,
            "model_id": model_id,
        },
        created_at=now + timedelta(microseconds=1),
    )
    db.add(asked)
    db.add(answered)
    await db.flush()
    return asked, answered
