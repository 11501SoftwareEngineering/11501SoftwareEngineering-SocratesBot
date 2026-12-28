from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import GenerationStatus, MessageSender
from app.crud.session import get_topic_course_id, is_course_student
from app.models.course import CourseMembership
from app.models.message import DialogueMessage
from app.models.report_attempt import ReportAttempt
from app.models.session import Session
from app.models.user import User
from app.services.attempt_lease import LEASE


async def list_for_session(db: AsyncSession, session_id: UUID) -> list[ReportAttempt]:
    statement = (
        select(ReportAttempt)
        .where(ReportAttempt.session_id == session_id)
        .order_by(ReportAttempt.created_at, ReportAttempt.id)
    )
    return list(await db.scalars(statement))


async def list_for_sessions(
    db: AsyncSession, session_ids: list[UUID]
) -> list[ReportAttempt]:
    if not session_ids:
        return []
    statement = (
        select(ReportAttempt)
        .where(ReportAttempt.session_id.in_(session_ids))
        .order_by(ReportAttempt.created_at, ReportAttempt.id)
    )
    return list(await db.scalars(statement))


async def insert_pending(
    db: AsyncSession, session_id: UUID, progress: dict | None = None
) -> ReportAttempt:
    """Create a pending attempt. ``progress`` is the snapshot the report uses."""
    attempt = ReportAttempt(
        session_id=session_id,
        status=GenerationStatus.PENDING.value,
        generation_meta={} if progress is None else {"progress": progress},
        lease_expires_at=datetime.now(UTC) + LEASE,
    )
    db.add(attempt)
    await db.flush()
    return attempt


async def get_attempt(db: AsyncSession, attempt_id: UUID) -> ReportAttempt | None:
    return await db.get(ReportAttempt, attempt_id)


async def read_translation(db: AsyncSession, attempt_id: UUID, cache_key: str):
    return await db.scalar(
        select(ReportAttempt.generation_meta[cache_key]).where(
            ReportAttempt.id == attempt_id, ReportAttempt.status == "ready"
        )
    )


async def save_translation(
    db: AsyncSession, attempt_id: UUID, cache_key: str, value: dict
):
    result = await db.execute(
        update(ReportAttempt)
        .where(ReportAttempt.id == attempt_id, ReportAttempt.status == "ready")
        .values(
            generation_meta=func.coalesce(
                ReportAttempt.generation_meta, literal({}, JSONB)
            ).op("||")(literal({cache_key: value}, JSONB))
        )
    )
    if result.rowcount != 1:
        raise ValueError("Ready report no longer exists")


async def mark_processing(db: AsyncSession, attempt_id: UUID) -> None:
    await db.execute(
        update(ReportAttempt)
        .where(
            ReportAttempt.id == attempt_id,
            ReportAttempt.status == GenerationStatus.PENDING.value,
        )
        .values(
            status=GenerationStatus.PROCESSING.value,
            lease_expires_at=datetime.now(UTC) + LEASE,
        )
    )


async def extend_lease(db: AsyncSession, attempt_id: UUID) -> None:
    await db.execute(
        update(ReportAttempt)
        .where(
            ReportAttempt.id == attempt_id,
            ReportAttempt.status == GenerationStatus.PROCESSING.value,
        )
        .values(lease_expires_at=datetime.now(UTC) + LEASE)
    )


async def list_processing(db: AsyncSession) -> list[ReportAttempt]:
    statement = select(ReportAttempt).where(
        ReportAttempt.status.in_(
            (GenerationStatus.PENDING.value, GenerationStatus.PROCESSING.value)
        )
    )
    return list(await db.scalars(statement))


async def mark_ready(
    db: AsyncSession,
    attempt_id: UUID,
    body: dict,
    *,
    prompt_stage: str,
    prompt_version: str,
    report_metadata: dict | None = None,
) -> None:
    await db.execute(
        update(ReportAttempt)
        .where(
            ReportAttempt.id == attempt_id,
            ReportAttempt.status == GenerationStatus.PROCESSING.value,
        )
        .values(
            status=GenerationStatus.READY.value,
            result_json=body,
            generation_meta=func.coalesce(
                ReportAttempt.generation_meta, literal({}, JSONB)
            ).op("||")(
                literal(
                    {
                        **(report_metadata or {}),
                        "prompt_stage": prompt_stage,
                        "prompt_version": prompt_version,
                    },
                    JSONB,
                )
            ),
        )
    )


async def mark_failed(db: AsyncSession, attempt_id: UUID) -> None:
    await db.execute(
        update(ReportAttempt)
        .where(
            ReportAttempt.id == attempt_id,
            ReportAttempt.status == GenerationStatus.PROCESSING.value,
        )
        .values(status=GenerationStatus.FAILED.value)
    )


async def owned_session(
    db: AsyncSession, *, session_id: UUID, user_id: UUID
) -> Session | None:
    """Return the session only for its owner while they are a student of the course."""
    session = await db.get(Session, session_id)
    if session is None or session.user_id != user_id:
        return None
    course_id = await get_topic_course_id(db, session.topic_id)
    if course_id is None or not await is_course_student(
        db, user_id=user_id, course_id=course_id
    ):
        return None
    return session


async def topic_dialogues(
    db: AsyncSession, topic_id: UUID
) -> list[tuple[Session, str]]:
    statement = (
        select(Session, User.name)
        .join(User, User.id == Session.user_id)
        .where(Session.topic_id == topic_id)
    )
    rows = await db.execute(statement)
    return [(session, name) for session, name in rows.all()]


async def class_size(db: AsyncSession, course_id: UUID) -> int:
    statement = (
        select(func.count())
        .select_from(CourseMembership)
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.role == "STUDENT",
            CourseMembership.left_at.is_(None),
        )
    )
    return int(await db.scalar(statement) or 0)


async def student_turn_count(db: AsyncSession, session_id: UUID) -> int:
    statement = select(DialogueMessage).where(
        DialogueMessage.session_id == session_id,
        DialogueMessage.sender == MessageSender.STUDENT,
    )
    return len(list(await db.scalars(statement)))


async def save_source(
    db: AsyncSession, attempt_id: UUID, source: dict, digest: str
) -> None:
    """Freeze the report input before calling the provider; metadata is private."""
    result = await db.execute(
        update(ReportAttempt)
        .where(
            ReportAttempt.id == attempt_id,
            ReportAttempt.status == GenerationStatus.PROCESSING.value,
        )
        .values(
            generation_meta=func.coalesce(
                ReportAttempt.generation_meta, literal({}, JSONB)
            ).op("||")(
                literal({"report_source": source, "source_digest": digest}, JSONB)
            )
        )
    )

    if result.rowcount != 1:
        raise ValueError("Report attempt is no longer processing")
