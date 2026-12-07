"""Read-only aggregate queries for the admin console.

Kept separate from the per-domain CRUD modules so the admin console does not
change any existing query used by the rest of the app.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, case, func, literal_column, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole
from app.crud.course import MEMBERSHIP_STUDENT
from app.models.ai_usage import AiUsageEvent
from app.models.course import Course, CourseInstructor, CourseMembership
from app.models.session import Session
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


async def list_ai_usage_events(
    db: AsyncSession, *, start: datetime, end: datetime
) -> list[AiUsageEvent]:
    """Return every recorded AI call in ``[start, end)`` across all teachers."""
    return list(
        await db.scalars(
            select(AiUsageEvent).where(
                AiUsageEvent.started_at >= start,
                AiUsageEvent.started_at < end,
            )
        )
    )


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
