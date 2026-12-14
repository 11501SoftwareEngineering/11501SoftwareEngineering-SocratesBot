"""Read-only aggregate queries for the admin console.

Kept separate from the per-domain CRUD modules so the admin console does not
change any existing query used by the rest of the app.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Select,
    case,
    exists,
    func,
    literal_column,
    or_,
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole
from app.crud.course import MEMBERSHIP_STUDENT
from app.models.ai_usage import AiUsageEvent, AiUsagePayload
from app.models.course import Course, CourseInstructor, CourseMembership
from app.models.lookup_message import LookupMessage
from app.models.message import DialogueMessage
from app.models.session import Session
from app.models.teacher_ai_settings import TeacherAiSettings
from app.models.topic import Topic
from app.models.user import User, UserPassword


@dataclass(frozen=True)
class UserRow:
    id: uuid.UUID
    account_id: str
    name: str
    role: str
    must_change_password: bool
    course_count: int
    created_at: datetime


@dataclass(frozen=True)
class UserCourseRow:
    course_id: uuid.UUID
    course_name: str
    course_role: str
    joined_at: datetime | None
    left_at: datetime | None


@dataclass(frozen=True)
class PersonRow:
    id: uuid.UUID
    account_id: str
    name: str


@dataclass(frozen=True)
class CourseRow:
    id: uuid.UUID
    name: str
    description: str | None
    invitation_code: str
    creator: PersonRow
    instructors: list[PersonRow]
    student_count: int
    topic_count: int
    created_at: datetime


@dataclass(frozen=True)
class MemberRow:
    user: PersonRow
    role: str
    joined_at: datetime


@dataclass(frozen=True)
class TopicRow:
    id: uuid.UUID
    title: str
    stage: str
    session_count: int
    created_at: datetime


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _user_course_count():
    """Correlated count of active memberships plus courses taught."""
    memberships = (
        select(func.count())
        .select_from(CourseMembership)
        .where(
            CourseMembership.user_id == User.id,
            CourseMembership.left_at.is_(None),
        )
        .scalar_subquery()
    )
    taught = (
        select(func.count())
        .select_from(CourseInstructor)
        .where(CourseInstructor.teacher_id == User.id)
        .scalar_subquery()
    )
    return (memberships + taught).label("course_count")


def _user_select() -> Select:
    return select(
        User.id,
        User.account_id,
        User.name,
        User.role,
        func.coalesce(UserPassword.must_change_password, False).label(
            "must_change_password"
        ),
        _user_course_count(),
        User.created_at,
    ).outerjoin(UserPassword, UserPassword.user_id == User.id)


def _to_user_row(row) -> UserRow:
    return UserRow(
        id=row.id,
        account_id=row.account_id,
        name=row.name,
        role=row.role,
        must_change_password=bool(row.must_change_password),
        course_count=int(row.course_count),
        created_at=row.created_at,
    )


ACCOUNT_CATEGORIES = ("USER", "TEACHER", "ADMIN")


def _account_category(super_admin_accounts: list[str]):
    """``ADMIN`` for config-elevated accounts, otherwise the stored role.

    Super admins keep a ``USER``/``TEACHER`` row in the DB; the console lists
    them only under ``ADMIN``.
    """
    return case(
        (User.account_id.in_(super_admin_accounts), literal_column("'ADMIN'")),
        else_=User.role,
    )


async def list_users(
    db: AsyncSession,
    *,
    category: str,
    super_admin_accounts: list[str],
    q: str | None,
    offset: int,
    limit: int,
) -> tuple[list[UserRow], int, dict[str, int]]:
    """Return one page of one account category, its total and per-category counts.

    Args:
        db: Async SQLAlchemy session.
        category: ``USER``, ``TEACHER`` or ``ADMIN``.
        super_admin_accounts: Account ids treated as ``ADMIN``.
        q: Optional keyword matched against account id and name.
        offset: Rows to skip.
        limit: Page size.

    Returns:
        ``(rows, total, counts)``; ``counts`` holds every category's number of
        accounts matching ``q`` (so tab badges follow the search).
    """
    keyword_filters = []
    if q:
        pattern = _like_pattern(q)
        keyword_filters.append(
            or_(
                User.account_id.ilike(pattern, escape="\\"),
                User.name.ilike(pattern, escape="\\"),
            )
        )
    account_category = _account_category(super_admin_accounts)
    grouped = (
        await db.execute(
            select(account_category, func.count())
            .where(*keyword_filters)
            .group_by(account_category)
        )
    ).all()
    counts = dict.fromkeys(ACCOUNT_CATEGORIES, 0)
    for name, count in grouped:
        if name in counts:
            counts[name] = int(count)
    rows = (
        await db.execute(
            _user_select()
            .where(*keyword_filters, account_category == category)
            .order_by(User.created_at.desc(), User.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [_to_user_row(row) for row in rows], counts.get(category, 0), counts


async def update_user_name(
    db: AsyncSession, user_id: uuid.UUID, name: str
) -> UserRow | None:
    """Set a user's display name and commit.

    Returns:
        The updated row, read back in the same transaction, or ``None`` when no
        user has ``user_id``.
    """
    updated = await db.scalar(
        update(User).where(User.id == user_id).values(name=name).returning(User.id)
    )
    if updated is None:
        await db.rollback()
        return None
    row = (await db.execute(_user_select().where(User.id == user_id))).one()
    await db.commit()
    return _to_user_row(row)


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> UserRow | None:
    """Return one user row with the same fields as the list."""
    row = (await db.execute(_user_select().where(User.id == user_id))).first()
    return None if row is None else _to_user_row(row)


async def list_user_courses(
    db: AsyncSession, user_id: uuid.UUID
) -> list[UserCourseRow]:
    """Return courses the user teaches, then courses joined (incl. left ones)."""
    taught = (
        await db.execute(
            select(Course.id, Course.name)
            .join(CourseInstructor, CourseInstructor.course_id == Course.id)
            .where(CourseInstructor.teacher_id == user_id)
            .order_by(Course.created_at.desc())
        )
    ).all()
    joined = (
        await db.execute(
            select(
                Course.id,
                Course.name,
                CourseMembership.role,
                CourseMembership.joined_at,
                CourseMembership.left_at,
            )
            .join(CourseMembership, CourseMembership.course_id == Course.id)
            .where(CourseMembership.user_id == user_id)
            .order_by(CourseMembership.joined_at.desc())
        )
    ).all()
    return [
        UserCourseRow(
            course_id=row.id,
            course_name=row.name,
            course_role=UserRole.TEACHER.value,
            joined_at=None,
            left_at=None,
        )
        for row in taught
    ] + [
        UserCourseRow(
            course_id=row.id,
            course_name=row.name,
            course_role=row.role,
            joined_at=row.joined_at,
            left_at=row.left_at,
        )
        for row in joined
    ]


def _active_student_count():
    return (
        select(func.count())
        .select_from(CourseMembership)
        .where(
            CourseMembership.course_id == Course.id,
            CourseMembership.role == MEMBERSHIP_STUDENT,
            CourseMembership.left_at.is_(None),
        )
        .scalar_subquery()
        .label("student_count")
    )


def _topic_count():
    return (
        select(func.count())
        .select_from(Topic)
        .where(Topic.course_id == Course.id)
        .scalar_subquery()
        .label("topic_count")
    )


def _course_select() -> Select:
    return select(
        Course,
        User.id.label("creator_id"),
        User.account_id.label("creator_account_id"),
        User.name.label("creator_name"),
        _active_student_count(),
        _topic_count(),
    ).join(User, User.id == Course.created_by)


async def _instructors_by_course(
    db: AsyncSession, course_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[PersonRow]]:
    if not course_ids:
        return {}
    rows = (
        await db.execute(
            select(CourseInstructor.course_id, User.id, User.account_id, User.name)
            .join(User, User.id == CourseInstructor.teacher_id)
            .where(CourseInstructor.course_id.in_(course_ids))
            .order_by(User.account_id)
        )
    ).all()
    result: dict[uuid.UUID, list[PersonRow]] = {cid: [] for cid in course_ids}
    for course_id, uid, account_id, name in rows:
        result[course_id].append(PersonRow(id=uid, account_id=account_id, name=name))
    return result


def _to_course_row(row, instructors: list[PersonRow]) -> CourseRow:
    course: Course = row.Course
    return CourseRow(
        id=course.id,
        name=course.name,
        description=course.description,
        invitation_code=course.invitation_code,
        creator=PersonRow(
            id=row.creator_id,
            account_id=row.creator_account_id,
            name=row.creator_name,
        ),
        instructors=instructors,
        student_count=int(row.student_count),
        topic_count=int(row.topic_count),
        created_at=course.created_at,
    )


async def list_courses(
    db: AsyncSession,
    *,
    q: str | None,
    offset: int,
    limit: int,
) -> tuple[list[CourseRow], int]:
    """Return one page of courses (newest first) and the total match count."""
    filters = []
    if q:
        filters.append(Course.name.ilike(_like_pattern(q), escape="\\"))
    total = await db.scalar(select(func.count()).select_from(Course).where(*filters))
    rows = (
        await db.execute(
            _course_select()
            .where(*filters)
            .order_by(Course.created_at.desc(), Course.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    instructors = await _instructors_by_course(db, [row.Course.id for row in rows])
    return [_to_course_row(row, instructors[row.Course.id]) for row in rows], int(
        total or 0
    )


async def get_course(db: AsyncSession, course_id: uuid.UUID) -> CourseRow | None:
    """Return one course row with the same fields as the list."""
    row = (await db.execute(_course_select().where(Course.id == course_id))).first()
    if row is None:
        return None
    instructors = await _instructors_by_course(db, [course_id])
    return _to_course_row(row, instructors[course_id])


async def list_course_members(
    db: AsyncSession, course_id: uuid.UUID
) -> list[MemberRow]:
    """Return the course's current students and TAs (members who left are hidden)."""
    rows = (
        await db.execute(
            select(
                User.id,
                User.account_id,
                User.name,
                CourseMembership.role,
                CourseMembership.joined_at,
            )
            .join(User, User.id == CourseMembership.user_id)
            .where(
                CourseMembership.course_id == course_id,
                CourseMembership.left_at.is_(None),
            )
            .order_by(CourseMembership.joined_at, User.account_id)
        )
    ).all()
    return [
        MemberRow(
            user=PersonRow(id=row.id, account_id=row.account_id, name=row.name),
            role=row.role,
            joined_at=row.joined_at,
        )
        for row in rows
    ]


async def list_course_topics(db: AsyncSession, course_id: uuid.UUID) -> list[TopicRow]:
    """Return the course's topics with their session counts."""
    session_count = (
        select(func.count())
        .select_from(Session)
        .where(Session.topic_id == Topic.id)
        .scalar_subquery()
        .label("session_count")
    )
    rows = (
        await db.execute(
            select(Topic.id, Topic.title, Topic.stage, session_count, Topic.created_at)
            .where(Topic.course_id == course_id)
            .order_by(Topic.created_at)
        )
    ).all()
    return [
        TopicRow(
            id=row.id,
            title=row.title,
            stage=row.stage,
            session_count=int(row.session_count),
            created_at=row.created_at,
        )
        for row in rows
    ]


@dataclass(frozen=True)
class AiTeacherUsageRow:
    teacher_id: uuid.UUID
    account_id: str
    name: str
    api_key_configured: bool
    request_count: int
    # Tokens cover every key; cost covers system-key calls only (what a teacher
    # spends on their own key is not shown to admins).
    # ``None`` when a successful call in range lacks the value (never a false zero).
    total_tokens: int | None
    server_cost_usd: Decimal | None
    failed_count: int
    completed_count: int
    last_used_at: datetime | None


@dataclass(frozen=True)
class AiEventRow:
    id: uuid.UUID
    started_at: datetime
    teacher_id: uuid.UUID
    teacher_account_id: str
    teacher_name: str
    course_id: uuid.UUID | None
    course_name: str | None
    topic_id: uuid.UUID | None
    topic_title: str | None
    session_id: uuid.UUID | None
    stage: str
    task: str
    model_id: str
    credential_source: str
    status: str
    error_reason: str | None
    http_status: int | None
    latency_ms: int | None
    total_tokens: int | None
    cost_usd: Decimal | None
    has_payload: bool


@dataclass(frozen=True)
class AiEventStats:
    request_count: int
    # Tokens by key source; cost for system-key calls only.
    teacher_tokens: int | None
    server_tokens: int | None
    server_cost_usd: Decimal | None
    failed_count: int
    completed_count: int


def _known_sum(column, *, where=None):
    """``SUM`` over the matching calls; 0 for none.

    NULL when a successful call lacks the value. Failed calls without usage
    (e.g. HTTP 429) and still-running calls do not make the total unknown.
    """
    unknown_where = column.is_(None) & (AiUsageEvent.status == "success")
    if where is not None:
        unknown_where = unknown_where & where
    unknown = func.count().filter(unknown_where)
    total = func.sum(column) if where is None else func.sum(column).filter(where)
    return case((unknown > 0, None), else_=func.coalesce(total, 0))


def _usage_columns():
    """Calls and tokens for every key; cost for system-key calls only."""
    event = AiUsageEvent
    server = event.credential_source == "server"
    teacher = event.credential_source == "teacher"
    return (
        func.count().label("request_count"),
        _known_sum(event.total_tokens).label("total_tokens"),
        _known_sum(event.total_tokens, where=teacher).label("teacher_tokens"),
        _known_sum(event.total_tokens, where=server).label("server_tokens"),
        _known_sum(event.cost_usd, where=server).label("server_cost_usd"),
        func.count().filter(event.status == "failed").label("failed_count"),
        func.count()
        .filter(event.status.in_(("success", "failed")))
        .label("completed_count"),
    )


def _event_range(start: datetime | None, end: datetime | None) -> list:
    clauses = []
    if start is not None:
        clauses.append(AiUsageEvent.started_at >= start)
    if end is not None:
        clauses.append(AiUsageEvent.started_at < end)
    return clauses


async def list_ai_teacher_usage(
    db: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
) -> list[AiTeacherUsageRow]:
    """One row per teacher: every TEACHER account, including those with no
    usage, plus any other user with AI calls in range."""
    usage = (
        select(
            AiUsageEvent.teacher_id.label("teacher_id"),
            *_usage_columns(),
            func.max(AiUsageEvent.started_at).label("last_used_at"),
        )
        .where(*_event_range(start, end))
        .group_by(AiUsageEvent.teacher_id)
        .subquery()
    )
    configured = TeacherAiSettings.api_key_ciphertext.is_not(None) & (
        TeacherAiSettings.api_key_ciphertext != ""
    )
    is_teacher = User.role == UserRole.TEACHER.value
    rows = (
        await db.execute(
            select(
                User.id,
                User.account_id,
                User.name,
                func.coalesce(configured, False).label("api_key_configured"),
                func.coalesce(usage.c.request_count, 0).label("request_count"),
                case(
                    (usage.c.teacher_id.is_(None), 0), else_=usage.c.total_tokens
                ).label("total_tokens"),
                case(
                    (usage.c.teacher_id.is_(None), 0), else_=usage.c.server_cost_usd
                ).label("server_cost_usd"),
                func.coalesce(usage.c.failed_count, 0).label("failed_count"),
                func.coalesce(usage.c.completed_count, 0).label("completed_count"),
                usage.c.last_used_at,
            )
            .outerjoin(usage, usage.c.teacher_id == User.id)
            .outerjoin(TeacherAiSettings, TeacherAiSettings.user_id == User.id)
            .where(is_teacher | usage.c.teacher_id.is_not(None))
            .order_by(User.created_at, User.id)
        )
    ).all()
    return [
        AiTeacherUsageRow(
            teacher_id=row.id,
            account_id=row.account_id,
            name=row.name,
            api_key_configured=bool(row.api_key_configured),
            request_count=int(row.request_count),
            total_tokens=row.total_tokens,
            server_cost_usd=row.server_cost_usd,
            failed_count=int(row.failed_count),
            completed_count=int(row.completed_count),
            last_used_at=row.last_used_at,
        )
        for row in rows
    ]


def _event_select() -> Select:
    event = AiUsageEvent
    has_payload = exists().where(AiUsagePayload.event_id == event.id)
    return (
        select(
            event.id,
            event.started_at,
            event.teacher_id,
            User.account_id,
            User.name,
            event.course_id,
            Course.name.label("course_name"),
            event.topic_id,
            Topic.title.label("topic_title"),
            event.session_id,
            event.stage,
            event.task,
            event.model_id,
            event.credential_source,
            event.status,
            event.error_reason,
            event.http_status,
            event.latency_ms,
            event.total_tokens,
            event.cost_usd,
            has_payload.label("has_payload"),
        )
        .join(User, User.id == event.teacher_id)
        .outerjoin(Course, Course.id == event.course_id)
        .outerjoin(Topic, Topic.id == event.topic_id)
    )


def _to_event_row(row) -> AiEventRow:
    return AiEventRow(
        id=row.id,
        started_at=row.started_at,
        teacher_id=row.teacher_id,
        teacher_account_id=row.account_id,
        teacher_name=row.name,
        course_id=row.course_id,
        course_name=row.course_name,
        topic_id=row.topic_id,
        topic_title=row.topic_title,
        session_id=row.session_id,
        stage=row.stage,
        task=row.task,
        model_id=row.model_id,
        credential_source=row.credential_source,
        status=row.status,
        error_reason=row.error_reason,
        http_status=row.http_status,
        latency_ms=row.latency_ms,
        total_tokens=row.total_tokens,
        cost_usd=row.cost_usd,
        has_payload=bool(row.has_payload),
    )


async def list_ai_events(
    db: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
    teacher_id: uuid.UUID | None,
    status: str | None,
    stage: str | None,
    offset: int,
    course_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    limit: int,
) -> tuple[list[AiEventRow], AiEventStats]:
    """Newest AI calls first, plus totals over every call matching the filters."""
    where = _event_range(start, end)
    if teacher_id is not None:
        where.append(AiUsageEvent.teacher_id == teacher_id)
    if course_id is not None:
        where.append(AiUsageEvent.course_id == course_id)
    if topic_id is not None:
        where.append(AiUsageEvent.topic_id == topic_id)
    if session_id is not None:
        where.append(AiUsageEvent.session_id == session_id)
    if status is not None:
        where.append(AiUsageEvent.status == status)
    if stage is not None:
        where.append(AiUsageEvent.stage == stage)

    totals = (await db.execute(select(*_usage_columns()).where(*where))).one()
    stats = AiEventStats(
        request_count=int(totals.request_count),
        teacher_tokens=totals.teacher_tokens,
        server_tokens=totals.server_tokens,
        server_cost_usd=totals.server_cost_usd,
        failed_count=int(totals.failed_count),
        completed_count=int(totals.completed_count),
    )
    rows = (
        await db.execute(
            _event_select()
            .where(*where)
            .order_by(AiUsageEvent.started_at.desc(), AiUsageEvent.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [_to_event_row(row) for row in rows], stats


@dataclass(frozen=True)
class AiPayloadRow:
    request_json: dict
    response_text: str | None
    response_truncated: bool


async def get_ai_event(
    db: AsyncSession, event_id: uuid.UUID
) -> tuple[AiEventRow, AiPayloadRow | None] | None:
    """One AI call and its raw payload (``None`` once deleted by retention)."""
    row = (
        await db.execute(_event_select().where(AiUsageEvent.id == event_id))
    ).one_or_none()
    if row is None:
        return None
    payload = await db.get(AiUsagePayload, event_id)
    return _to_event_row(row), None if payload is None else AiPayloadRow(
        request_json=payload.request_json,
        response_text=payload.response_text,
        response_truncated=payload.response_truncated,
    )


@dataclass(frozen=True)
class SessionRow:
    id: uuid.UUID
    student_id: uuid.UUID
    student_account_id: str
    student_name: str
    course_id: uuid.UUID
    course_name: str
    topic_id: uuid.UUID
    topic_title: str
    status: str
    outcome: str
    goal_reached: bool
    ending_reason: str | None
    started_at: datetime
    completed_at: datetime | None
    ended_at: datetime | None


@dataclass(frozen=True)
class SessionMessageRow:
    id: uuid.UUID
    sender: str
    content: str
    quote: str | None
    created_at: datetime


async def get_session(db: AsyncSession, session_id: uuid.UUID) -> SessionRow | None:
    """A conversation with its student, activity and course."""
    row = (
        await db.execute(
            select(
                Session.id,
                Session.user_id,
                User.account_id,
                User.name,
                Topic.course_id,
                Course.name.label("course_name"),
                Session.topic_id,
                Topic.title,
                Session.status,
                Session.outcome,
                Session.goal_reached,
                Session.ending_reason,
                Session.started_at,
                Session.completed_at,
                Session.ended_at,
            )
            .join(User, User.id == Session.user_id)
            .join(Topic, Topic.id == Session.topic_id)
            .join(Course, Course.id == Topic.course_id)
            .where(Session.id == session_id)
        )
    ).one_or_none()
    if row is None:
        return None
    return SessionRow(
        id=row.id,
        student_id=row.user_id,
        student_account_id=row.account_id,
        student_name=row.name,
        course_id=row.course_id,
        course_name=row.course_name,
        topic_id=row.topic_id,
        topic_title=row.title,
        status=row.status,
        outcome=row.outcome,
        goal_reached=row.goal_reached,
        ending_reason=row.ending_reason,
        started_at=row.started_at,
        completed_at=row.completed_at,
        ended_at=row.ended_at,
    )


async def list_session_messages(
    db: AsyncSession, session_id: uuid.UUID
) -> list[SessionMessageRow]:
    """The conversation, oldest first."""
    rows = await db.scalars(
        select(DialogueMessage)
        .where(DialogueMessage.session_id == session_id)
        .order_by(DialogueMessage.created_at, DialogueMessage.id)
    )
    return [
        SessionMessageRow(
            id=m.id,
            sender=m.sender,
            content=m.content,
            quote=None,
            created_at=m.created_at,
        )
        for m in rows
    ]


async def list_session_lookups(
    db: AsyncSession, session_id: uuid.UUID
) -> list[SessionMessageRow]:
    """The student's lookup questions and answers, oldest first."""
    rows = await db.scalars(
        select(LookupMessage)
        .where(LookupMessage.session_id == session_id)
        .order_by(LookupMessage.created_at, LookupMessage.id)
    )
    return [
        SessionMessageRow(
            id=m.id,
            sender=m.sender,
            content=m.content,
            quote=m.quote,
            created_at=m.created_at,
        )
        for m in rows
    ]


async def list_session_ai_events(
    db: AsyncSession, session_id: uuid.UUID
) -> list[AiEventRow]:
    """Every AI call made for the conversation, oldest first."""
    rows = (
        await db.execute(
            _event_select()
            .where(AiUsageEvent.session_id == session_id)
            .order_by(AiUsageEvent.started_at, AiUsageEvent.id)
        )
    ).all()
    return [_to_event_row(row) for row in rows]


async def get_people(
    db: AsyncSession, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, PersonRow]:
    """Return account id and name for each existing user id."""
    if not user_ids:
        return {}
    rows = (
        await db.execute(
            select(User.id, User.account_id, User.name).where(User.id.in_(user_ids))
        )
    ).all()
    return {
        row.id: PersonRow(id=row.id, account_id=row.account_id, name=row.name)
        for row in rows
    }
