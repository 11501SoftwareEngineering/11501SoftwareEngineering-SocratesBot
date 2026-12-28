from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import DialogueOutcome, MessageSender, SessionStatus
from app.crud.session import is_course_student
from app.models.message import DialogueMessage
from app.models.session import Session
from app.models.topic import Topic


async def load_owned_dialogue(
    db: AsyncSession,
    *,
    session_id: UUID,
    user_id: UUID,
) -> tuple[Session, Topic, list[DialogueMessage]] | None:
    """Return the dialogue only for its owner while they are a student of the course.

    Anyone else, including a student who left or was removed, looks the same as
    missing.
    """
    loaded = await load_dialogue(db, session_id=session_id)
    if loaded is None or loaded[0].user_id != user_id:
        return None
    if not await is_course_student(db, user_id=user_id, course_id=loaded[1].course_id):
        return None
    return loaded


async def load_dialogue(
    db: AsyncSession, *, session_id: UUID
) -> tuple[Session, Topic, list[DialogueMessage]] | None:
    """Return a dialogue with no access check, for background work.

    A report still has to be generated after its student has left the course.
    """
    session = await db.get(Session, session_id)
    if session is None:
        return None
    topic = await db.get(Topic, session.topic_id)
    if topic is None:
        return None
    messages = list(
        await db.scalars(
            select(DialogueMessage)
            .where(DialogueMessage.session_id == session_id)
            .order_by(DialogueMessage.created_at, DialogueMessage.id)
        )
    )
    return session, topic, messages


async def lock_session(db: AsyncSession, session_id: UUID) -> Session | None:
    """Lock the dialogue row and reload it before a reply is stored."""
    statement = (
        select(Session)
        .where(Session.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(statement)).scalar_one_or_none()


async def count_student_turns(db: AsyncSession, session_id: UUID) -> int:
    statement = (
        select(func.count())
        .select_from(DialogueMessage)
        .where(
            DialogueMessage.session_id == session_id,
            DialogueMessage.sender == MessageSender.STUDENT,
        )
    )
    return int(await db.scalar(statement) or 0)


async def count_messages(db: AsyncSession, session_id: UUID) -> int:
    statement = (
        select(func.count())
        .select_from(DialogueMessage)
        .where(DialogueMessage.session_id == session_id)
    )
    return int(await db.scalar(statement) or 0)


async def save_exchange(
    db: AsyncSession,
    *,
    session_id: UUID,
    content: str,
    request_id: UUID,
    reply: str,
    goal_reached: bool,
    prompt_stage: str,
    prompt_version: str,
    analysis: dict | None = None,
    progress: dict | None = None,
) -> UUID:
    """Store one student message and its AI reply in the current transaction.

    The session row is locked first, so the progress and readiness updates below
    are serialized with any other writer in this transaction.
    """
    if await lock_session(db, session_id) is None:
        raise LookupError("session not found")
    now = datetime.now(UTC)
    db.add(
        DialogueMessage(
            session_id=session_id,
            sender=MessageSender.STUDENT,
            content=content,
            request_id=request_id,
            created_at=now,
        )
    )
    ai_message = DialogueMessage(
        session_id=session_id,
        sender=MessageSender.AI,
        content=reply,
        generation_meta={
            "prompt_stage": prompt_stage,
            "prompt_version": prompt_version,
            **({"analysis": analysis} if analysis is not None else {}),
        },
        created_at=now + timedelta(microseconds=1),
    )
    db.add(ai_message)
    await db.flush()
    if goal_reached:
        await db.execute(
            update(Session)
            .where(Session.id == session_id)
            .values(goal_reached=True, awaiting_end_consent=True)
        )
    if progress is not None:
        await merge_session_meta(db, session_id, progress=progress)
    return ai_message.id


async def merge_session_meta(
    db: AsyncSession, session_id: UUID, **entries: object
) -> None:
    """Merge top-level keys into sessions.generation_meta, keeping the other keys."""
    await db.execute(
        update(Session)
        .where(Session.id == session_id)
        .values(
            generation_meta=func.coalesce(
                Session.generation_meta, literal({}, JSONB)
            ).op("||")(literal(entries, JSONB))
        )
    )


async def find_opening_translation(
    db: AsyncSession, topic_id: UUID, cache_key: str
) -> str | None:
    """Reuse only the generated opening translation, never another user's history."""
    value = Session.generation_meta[cache_key].astext
    return await db.scalar(
        select(value).where(Session.topic_id == topic_id, value.is_not(None)).limit(1)
    )


async def save_end(
    db: AsyncSession,
    *,
    session_id: UUID,
    outcome: str,
    status: str,
    goal_reached: bool,
    awaiting_end_consent: bool,
    ending_reason: str | None = None,
) -> None:
    values: dict[str, object] = {
        "outcome": outcome,
        "status": status,
        "goal_reached": goal_reached,
        "awaiting_end_consent": awaiting_end_consent,
    }
    if outcome in {DialogueOutcome.COMPLETED.value, DialogueOutcome.ENDED.value}:
        values["ended_at"] = datetime.now(UTC)
        values["ending_reason"] = ending_reason
    if status == SessionStatus.COMPLETED.value:
        values["completed_at"] = datetime.now(UTC)
    if outcome == DialogueOutcome.ABANDONED.value:
        values["status"] = SessionStatus.IN_PROGRESS.value
        values.pop("completed_at", None)
    await db.execute(update(Session).where(Session.id == session_id).values(**values))
