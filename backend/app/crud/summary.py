from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import GenerationStatus
from app.models.class_summary import ClassSummaryVersion, SummaryAttempt
from app.models.report_attempt import ReportAttempt
from app.models.session import Session
from app.models.topic import Topic
from app.services.attempt_lease import LEASE
from app.services.summary_text import public_summary, summary_sections


async def ready_report_bodies(
    db: AsyncSession, topic_id: UUID
) -> list[tuple[str, dict]]:
    statement = (
        select(ReportAttempt)
        .join(Session, Session.id == ReportAttempt.session_id)
        .where(
            Session.topic_id == topic_id,
            ReportAttempt.status == GenerationStatus.READY.value,
            ReportAttempt.result_json.is_not(None),
        )
        .order_by(ReportAttempt.created_at, ReportAttempt.id)
    )
    rows = list(await db.scalars(statement))
    latest: dict[UUID, ReportAttempt] = {}
    for row in rows:
        latest[row.session_id] = row
    return [(str(row.id), row.result_json or {}) for row in latest.values()]


async def has_open_dialogues(db: AsyncSession, topic_id: UUID) -> bool:
    return (
        await db.scalar(
            select(Session.id)
            .where(Session.topic_id == topic_id, Session.outcome == "open")
            .limit(1)
        )
        is not None
    )


async def ready_native_reports(db: AsyncSession, topic_id: UUID) -> list[dict]:
    sessions = list(
        await db.scalars(
            select(Session.id).where(
                Session.topic_id == topic_id,
                Session.outcome.in_(("completed", "ended")),
            )
        )
    )
    rows = list(
        await db.scalars(
            select(ReportAttempt)
            .where(ReportAttempt.session_id.in_(sessions))
            .order_by(ReportAttempt.created_at, ReportAttempt.id)
        )
    )
    latest = {row.session_id: row for row in rows}
    if any(
        sid not in latest
        or latest[sid].status != "ready"
        or not latest[sid].result_json
        for sid in sessions
    ):
        raise ValueError(
            "Wait for every eligible personal report to be ready; retry failed reports"
        )
    return [
        {
            "report_id": str(latest[sid].id),
            "session_id": str(sid),
            "metadata": latest[sid].generation_meta or {},
        }
        for sid in sessions
    ]


async def insert_attempt(
    db: AsyncSession, *, topic_id: UUID, request_json: dict
) -> SummaryAttempt:
    attempt = SummaryAttempt(
        topic_id=topic_id,
        status=GenerationStatus.PENDING.value,
        request_json=request_json,
        lease_expires_at=datetime.now(UTC) + LEASE,
    )
    db.add(attempt)
    await db.flush()
    return attempt


async def get_attempt(db: AsyncSession, attempt_id: UUID) -> SummaryAttempt | None:
    return await db.get(SummaryAttempt, attempt_id)


async def latest_attempt(db: AsyncSession, topic_id: UUID) -> SummaryAttempt | None:
    statement = (
        select(SummaryAttempt)
        .where(SummaryAttempt.topic_id == topic_id)
        .order_by(SummaryAttempt.created_at.desc(), SummaryAttempt.id.desc())
        .limit(1)
    )
    return await db.scalar(statement)


async def mark_processing(db: AsyncSession, attempt_id: UUID) -> bool:
    result = await db.execute(
        update(SummaryAttempt)
        .where(
            SummaryAttempt.id == attempt_id,
            SummaryAttempt.status == GenerationStatus.PENDING.value,
        )
        .values(
            status=GenerationStatus.PROCESSING.value,
            lease_expires_at=datetime.now(UTC) + LEASE,
        )
        .returning(SummaryAttempt.id)
    )
    return result.scalar_one_or_none() is not None


async def extend_lease(db: AsyncSession, attempt_id: UUID) -> None:
    await db.execute(
        update(SummaryAttempt)
        .where(
            SummaryAttempt.id == attempt_id,
            SummaryAttempt.status == GenerationStatus.PROCESSING.value,
        )
        .values(lease_expires_at=datetime.now(UTC) + LEASE)
    )


async def list_processing(db: AsyncSession) -> list[SummaryAttempt]:
    statement = select(SummaryAttempt).where(
        SummaryAttempt.status.in_(
            (GenerationStatus.PENDING.value, GenerationStatus.PROCESSING.value)
        )
    )
    return list(await db.scalars(statement))


async def mark_failed(db: AsyncSession, attempt_id: UUID) -> None:
    await db.execute(
        update(SummaryAttempt)
        .where(
            SummaryAttempt.id == attempt_id,
            SummaryAttempt.status.in_(
                (GenerationStatus.PENDING.value, GenerationStatus.PROCESSING.value)
            ),
        )
        .values(status=GenerationStatus.FAILED.value)
    )


def _document(draft: dict, previous: dict | None) -> dict:
    kept = previous or {}
    return {
        "status": "draft",
        "overview": draft["overview"],
        "viewpoint_summary": draft["viewpoint_summary"],
        "denominator": draft["denominator"],
        "groups": draft["groups"],
        "ungrouped_report_ids": draft["ungrouped_report_ids"],
        **(
            {"native_synthesis": draft["native_synthesis"]}
            if "native_synthesis" in draft
            else {}
        ),
        "published": kept.get("published"),
        "published_version": kept.get("published_version"),
        "ever_published": False,
    }


def was_published(row: ClassSummaryVersion) -> bool:
    """Whether students could ever read this version.

    Rows stored before ``ever_published`` existed are judged by their status.
    An old review that was replaced without publishing also says withdrawn, so
    it counts as published instead of being overwritten.
    """
    marked = row.body.get("ever_published")
    if marked is not None:
        return bool(marked)
    return (
        row.body.get("status") in {"published", "withdrawn"}
        or row.body.get("published_version") == row.version
    )


def next_version(latest: ClassSummaryVersion | None) -> int:
    """The version new content is stored as.

    Only publishing uses up a version: an unpublished draft is replaced in
    place, and a version that was published is never changed.
    """
    if latest is None:
        return 1
    return latest.version + 1 if was_published(latest) else latest.version


async def _advance_to_summary(db: AsyncSession, topic: Topic) -> None:
    if topic.stage != "conversation":
        return
    topic.stage = "summary"


async def _mark_ready(
    db: AsyncSession,
    attempt_id: UUID,
    draft: dict,
    *,
    prompt_stage: str,
    prompt_version: str,
) -> bool:
    result = await db.execute(
        update(SummaryAttempt)
        .where(
            SummaryAttempt.id == attempt_id,
            SummaryAttempt.status == GenerationStatus.PROCESSING.value,
        )
        .values(
            status=GenerationStatus.READY.value,
            result_json=draft,
            generation_meta=func.coalesce(
                SummaryAttempt.generation_meta, literal({}, JSONB)
            ).op("||")(
                literal(
                    {"prompt_stage": prompt_stage, "prompt_version": prompt_version},
                    JSONB,
                )
            ),
        )
        .returning(SummaryAttempt.id)
    )
    return result.scalar_one_or_none() is not None


async def store_ready_summary(
    db: AsyncSession,
    *,
    attempt_id: UUID,
    topic_id: UUID,
    draft: dict,
    prompt_stage: str,
    prompt_version: str,
) -> None:
    topic = (
        await db.execute(select(Topic).where(Topic.id == topic_id).with_for_update())
    ).scalar_one_or_none()
    newest = await latest_attempt(db, topic_id)
    if newest is None or newest.id != attempt_id:
        await mark_failed(db, attempt_id)
        return
    if topic is None or await has_open_dialogues(db, topic_id):
        raise ValueError("Dialogues must end before summary becomes ready")
    if "native_synthesis" in draft:
        current = await ready_native_reports(db, topic_id)
        captured = draft["native_synthesis"]["sources"]
        if {row["report_id"] for row in current} != {
            row["report_id"] for row in captured
        }:
            raise ValueError("Report cohort changed while generating; retry synthesis")
    if not await _mark_ready(
        db,
        attempt_id,
        draft,
        prompt_stage=prompt_stage,
        prompt_version=prompt_version,
    ):
        return
    row = await latest_summary(db, topic_id, fresh=True)
    body = _document(draft, None if row is None else row.body)
    await upsert_summary_version(
        db, topic_id=topic_id, version=next_version(row), body=body
    )
    await _advance_to_summary(db, topic)


async def upsert_summary_version(
    db: AsyncSession, *, topic_id: UUID, version: int, body: dict
) -> ClassSummaryVersion:
    """Insert this version, or replace its body when that version already exists."""
    existing = await summary_version(db, topic_id, version)
    if existing is None:
        existing = ClassSummaryVersion(topic_id=topic_id, version=version, body=body)
        db.add(existing)
    else:
        existing.body = body
    await db.flush()
    return existing


async def delete_draft(db: AsyncSession, topic_id: UUID) -> None:
    """Delete everything stored after the last version that was published.

    Rows from before the current rule can hold several drafts; all of them go.
    The newest row says what students see, so that part moves to the row that
    becomes the newest. Caller holds the topic lock.
    """
    rows = await summary_versions(db, topic_id, fresh=True)
    kept = next((row for row in reversed(rows) if was_published(row)), None)
    if kept is None or kept is rows[-1]:
        return
    kept.body = {
        **kept.body,
        "published": rows[-1].body.get("published"),
        "published_version": rows[-1].body.get("published_version"),
        "ever_published": True,
    }
    for row in rows:
        if row.version > kept.version:
            await db.delete(row)
    await db.flush()


async def latest_summary(
    db: AsyncSession, topic_id: UUID, *, fresh: bool = False
) -> ClassSummaryVersion | None:
    """Return the newest row.

    Pass ``fresh`` after taking the topic lock. Drafts are replaced in place,
    so a row this session loaded before waiting may be out of date.
    """
    statement = (
        select(ClassSummaryVersion)
        .where(ClassSummaryVersion.topic_id == topic_id)
        .order_by(ClassSummaryVersion.version.desc())
        .limit(1)
    )
    if fresh:
        statement = statement.execution_options(populate_existing=True)
    return await db.scalar(statement)


async def summary_versions(
    db: AsyncSession, topic_id: UUID, *, fresh: bool = False
) -> list[ClassSummaryVersion]:
    statement = (
        select(ClassSummaryVersion)
        .where(ClassSummaryVersion.topic_id == topic_id)
        .order_by(ClassSummaryVersion.version)
    )
    if fresh:
        statement = statement.execution_options(populate_existing=True)
    return list(await db.scalars(statement))


async def summary_version(
    db: AsyncSession, topic_id: UUID, version: int
) -> ClassSummaryVersion | None:
    statement = select(ClassSummaryVersion).where(
        ClassSummaryVersion.topic_id == topic_id,
        ClassSummaryVersion.version == version,
    )
    return await db.scalar(statement)


async def published_document(db: AsyncSession, topic_id: UUID) -> dict | None:
    statement = (
        select(ClassSummaryVersion.body["published"])
        .where(ClassSummaryVersion.topic_id == topic_id)
        .order_by(ClassSummaryVersion.version.desc())
        .limit(1)
    )
    published = await db.scalar(statement)
    if not published or "discussion_questions" in published:
        return published
    version = await published_version(db, topic_id)
    if version is None:
        return published
    row = await summary_version(db, topic_id, version)
    if row is None or not row.body.get("native_synthesis"):
        return published
    sections = summary_sections({**row.body, **published})
    return public_summary({**row.body, **published, **sections})


async def published_version(db: AsyncSession, topic_id: UUID) -> int | None:
    statement = (
        select(ClassSummaryVersion.body["published_version"])
        .where(ClassSummaryVersion.topic_id == topic_id)
        .order_by(ClassSummaryVersion.version.desc())
        .limit(1)
    )
    value = await db.scalar(statement)
    return None if value is None else int(value)
