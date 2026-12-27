"""CRUD helpers for courses, instructors, memberships and TA permissions."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.enums import STUDENT_VISIBLE_TOPIC_STAGES
from app.models.course import (
    Course,
    CourseInstructor,
    CourseMembership,
    CourseTaPermission,
)
from app.models.session import Session
from app.models.topic import Topic
from app.models.user import User

MEMBERSHIP_STUDENT = "STUDENT"
MEMBERSHIP_TA = "TA"

# (course, teacher_name, topic_count, student_count, db_role, ta_permissions)
# topic_count is the topics the viewer can open (all for staff, student-visible
# stages for students); student_count is active students;
# db_role is "TEACHER" / "TA" / "STUDENT"; ta_permissions is unordered.
MyCourseRow = tuple[Course, str, int, int, str, list[str]]


def _active_student_filters():
    return (
        CourseMembership.role == MEMBERSHIP_STUDENT,
        CourseMembership.left_at.is_(None),
    )


async def create_course_with_instructor(
    db: AsyncSession,
    *,
    name: str,
    description: str | None,
    created_by: UUID,
    invitation_code: str,
) -> Course:
    course = Course(
        name=name,
        description=description,
        created_by=created_by,
        invitation_code=invitation_code,
    )
    db.add(course)
    await db.flush()
    db.add(CourseInstructor(course_id=course.id, teacher_id=created_by))
    await db.flush()
    return course


async def get_course_by_id(db: AsyncSession, course_id: UUID) -> Course | None:
    return await db.get(Course, course_id)


async def get_course_by_invitation_code(db: AsyncSession, code: str) -> Course | None:
    statement = select(Course).where(Course.invitation_code == code)
    return await db.scalar(statement)


async def is_course_instructor(
    db: AsyncSession, *, course_id: UUID, teacher_id: UUID
) -> bool:
    statement = select(CourseInstructor.course_id).where(
        CourseInstructor.course_id == course_id,
        CourseInstructor.teacher_id == teacher_id,
    )
    return await db.scalar(statement) is not None


async def is_active_ta_anywhere(db: AsyncSession, user_id: UUID) -> bool:
    """Return whether ``user_id`` is an active TA of at least one course."""
    statement = select(
        select(CourseMembership.id)
        .where(
            CourseMembership.user_id == user_id,
            CourseMembership.role == MEMBERSHIP_TA,
            CourseMembership.left_at.is_(None),
        )
        .exists()
    )
    return bool(await db.scalar(statement))


def _course_count_subqueries(user_id: UUID, is_instructor):
    student_count = (
        select(func.count())
        .select_from(CourseMembership)
        .where(
            CourseMembership.course_id == Course.id,
            *_active_student_filters(),
        )
        .correlate(Course)
        .scalar_subquery()
    )
    is_ta = Course.id.in_(
        select(CourseMembership.course_id).where(
            CourseMembership.user_id == user_id,
            CourseMembership.role == MEMBERSHIP_TA,
            CourseMembership.left_at.is_(None),
        )
    )
    topic_count = (
        select(func.count())
        .select_from(Topic)
        .where(
            Topic.course_id == Course.id,
            or_(is_instructor, is_ta, Topic.stage.in_(STUDENT_VISIBLE_TOPIC_STAGES)),
        )
        .correlate(Course)
        .scalar_subquery()
    )
    return student_count, topic_count


async def list_my_course_rows(db: AsyncSession, user_id: UUID) -> list[MyCourseRow]:
    """Courses ``user_id`` instructs or is an active STUDENT/TA of, in one query.

    A course the user instructs is ``"TEACHER"`` even if a membership row also
    exists. ``permissions`` holds the TA grants of the user's membership.
    """
    creator = aliased(User)
    membership = aliased(CourseMembership)
    is_instructor = (
        select(CourseInstructor.course_id)
        .where(
            CourseInstructor.course_id == Course.id,
            CourseInstructor.teacher_id == user_id,
        )
        .correlate(Course)
        .exists()
    )
    student_count, topic_count = _course_count_subqueries(user_id, is_instructor)
    role = case((is_instructor, "TEACHER"), else_=membership.role)
    permissions = (
        select(func.array_agg(CourseTaPermission.permission))
        .where(CourseTaPermission.course_membership_id == membership.id)
        .scalar_subquery()
    )
    statement = (
        select(
            Course,
            creator.name,
            topic_count,
            student_count,
            role,
            permissions,
        )
        .join(creator, creator.id == Course.created_by)
        .outerjoin(
            membership,
            and_(
                membership.course_id == Course.id,
                membership.user_id == user_id,
                membership.left_at.is_(None),
            ),
        )
        .where(or_(is_instructor, membership.id.is_not(None)))
        .order_by(Course.name.asc(), Course.id.asc())
    )
    result = await db.execute(statement)
    rows: list[MyCourseRow] = []
    for course, teacher_name, topics, students, db_role, grants in result.all():
        rows.append(
            (
                course,
                teacher_name or "",
                int(topics or 0),
                int(students or 0),
                db_role,
                list(grants or []),
            )
        )
    return rows


async def get_course_role(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> str | None:
    """Return ``"TEACHER"`` / ``"TA"`` / ``"STUDENT"`` for an active member."""
    if await is_course_instructor(db, course_id=course_id, teacher_id=user_id):
        return "TEACHER"
    statement = select(CourseMembership.role).where(
        CourseMembership.course_id == course_id,
        CourseMembership.user_id == user_id,
        CourseMembership.left_at.is_(None),
    )
    return await db.scalar(statement)


async def count_active_students(db: AsyncSession, course_id: UUID) -> int:
    statement = (
        select(func.count())
        .select_from(CourseMembership)
        .where(CourseMembership.course_id == course_id, *_active_student_filters())
    )
    return int(await db.scalar(statement) or 0)


async def update_course(
    db: AsyncSession, course: Course, *, name: str, description: str | None
) -> Course:
    course.name = name
    course.description = description
    await db.flush()
    return course


async def get_user_name(db: AsyncSession, user_id: UUID) -> str:
    return await db.scalar(select(User.name).where(User.id == user_id)) or ""


async def delete_course(db: AsyncSession, course: Course) -> None:
    await db.delete(course)
    await db.flush()


async def get_student_membership(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> CourseMembership | None:
    """Return the active (not soft-left) STUDENT membership, if any."""
    statement = select(CourseMembership).where(
        CourseMembership.course_id == course_id,
        CourseMembership.user_id == user_id,
        *_active_student_filters(),
    )
    return await db.scalar(statement)


async def get_student_membership_row(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> CourseMembership | None:
    """Return the STUDENT membership row even if soft-left."""
    statement = select(CourseMembership).where(
        CourseMembership.course_id == course_id,
        CourseMembership.user_id == user_id,
        CourseMembership.role == MEMBERSHIP_STUDENT,
    )
    return await db.scalar(statement)


async def add_student_membership(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> CourseMembership:
    """Insert a STUDENT membership, or reactivate a soft-left one."""
    existing = await get_student_membership_row(
        db, course_id=course_id, user_id=user_id
    )
    now = datetime.now(UTC)
    if existing is None:
        membership = CourseMembership(
            course_id=course_id,
            user_id=user_id,
            role=MEMBERSHIP_STUDENT,
            left_at=None,
        )
        db.add(membership)
        await db.flush()
        return membership

    if existing.left_at is None:
        return existing

    existing.left_at = None
    existing.joined_at = now
    await db.flush()
    return existing


async def list_course_teachers(db: AsyncSession, course_id: UUID) -> list[User]:
    """Instructors of ``course_id``, by account."""
    statement = (
        select(User)
        .join(CourseInstructor, CourseInstructor.teacher_id == User.id)
        .where(CourseInstructor.course_id == course_id)
        .order_by(User.account_id.asc())
    )
    return list((await db.scalars(statement)).all())


async def list_course_members(
    db: AsyncSession, course_id: UUID, *, roles: tuple[str, ...]
) -> list[tuple[User, CourseMembership]]:
    """Active STUDENT/TA members (``roles`` are DB values), by account."""
    statement = (
        select(User, CourseMembership)
        .join(
            CourseMembership,
            CourseMembership.user_id == User.id,
        )
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.role.in_(roles),
            CourseMembership.left_at.is_(None),
        )
        .order_by(User.account_id.asc())
    )
    result = await db.execute(statement)
    return list(result.all())


async def soft_delete_student_membership_by_ids(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> bool:
    statement = (
        update(CourseMembership)
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.user_id == user_id,
            *_active_student_filters(),
        )
        .values(left_at=datetime.now(UTC))
    )
    result = await db.execute(statement)
    return (result.rowcount or 0) > 0


async def blacklist_membership(
    db: AsyncSession, membership: CourseMembership, *, blocked_by: UUID
) -> None:
    """Blacklist a membership; an active one is also soft-removed as of now."""
    now = datetime.now(UTC)
    if membership.left_at is None:
        membership.left_at = now
    membership.blocked_at = now
    membership.blocked_by = blocked_by
    await db.flush()


async def unblacklist_membership_by_ids(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> bool:
    """Lift the blacklist without re-adding the user (``left_at`` is kept)."""
    statement = (
        update(CourseMembership)
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.user_id == user_id,
            CourseMembership.blocked_at.is_not(None),
        )
        .values(blocked_at=None, blocked_by=None)
    )
    result = await db.execute(statement)
    return (result.rowcount or 0) > 0


async def list_blacklisted_members(
    db: AsyncSession, *, teacher_id: UUID, course_id: UUID | None = None
) -> list[tuple[Course, User, CourseMembership]]:
    """Blacklisted memberships in the courses ``teacher_id`` teaches, newest first."""
    statement = (
        select(Course, User, CourseMembership)
        .join(CourseInstructor, CourseInstructor.course_id == Course.id)
        .join(CourseMembership, CourseMembership.course_id == Course.id)
        .join(User, User.id == CourseMembership.user_id)
        .where(
            CourseInstructor.teacher_id == teacher_id,
            CourseMembership.blocked_at.is_not(None),
        )
        .order_by(CourseMembership.blocked_at.desc(), User.account_id.asc())
    )
    if course_id is not None:
        statement = statement.where(Course.id == course_id)
    result = await db.execute(statement)
    return list(result.all())


async def get_active_membership(
    db: AsyncSession,
    *,
    course_id: UUID,
    user_id: UUID,
    for_update: bool = False,
) -> CourseMembership | None:
    """Return the active (not soft-left) STUDENT or TA membership, if any.

    With ``for_update`` the row stays locked until the transaction ends, so
    a concurrent leave, removal or role change waits; a row that was soft-left
    while waiting is not returned, and ``role`` is the committed value.
    """
    statement = select(CourseMembership).where(
        CourseMembership.course_id == course_id,
        CourseMembership.user_id == user_id,
        CourseMembership.left_at.is_(None),
    )
    if for_update:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    return await db.scalar(statement)


async def get_membership(
    db: AsyncSession,
    *,
    course_id: UUID,
    user_id: UUID,
    for_update: bool = False,
) -> CourseMembership | None:
    """Return the membership row in any state (active or soft-left), if any.

    With ``for_update`` the row stays locked until the transaction ends and
    ``role`` / ``left_at`` are the committed values.
    """
    statement = select(CourseMembership).where(
        CourseMembership.course_id == course_id,
        CourseMembership.user_id == user_id,
    )
    if for_update:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    return await db.scalar(statement)


async def get_ta_permissions(
    db: AsyncSession, *, course_id: UUID, user_id: UUID
) -> list[str]:
    """Return the permissions granted to a TA (unordered; empty if none)."""
    statement = (
        select(CourseTaPermission.permission)
        .join(
            CourseMembership,
            CourseMembership.id == CourseTaPermission.course_membership_id,
        )
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.user_id == user_id,
        )
    )
    return list((await db.scalars(statement)).all())


async def list_ta_permissions(
    db: AsyncSession, *, course_id: UUID, user_ids: list[UUID]
) -> dict[UUID, list[str]]:
    """Map user id -> permissions held as a TA in ``course_id`` (unordered)."""
    if not user_ids:
        return {}
    rows = await db.execute(
        select(CourseMembership.user_id, CourseTaPermission.permission)
        .join(
            CourseMembership,
            CourseMembership.id == CourseTaPermission.course_membership_id,
        )
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.user_id.in_(user_ids),
        )
    )
    permissions: dict[UUID, list[str]] = {}
    for user_id, permission in rows.all():
        permissions.setdefault(user_id, []).append(permission)
    return permissions


def _add_ta_permission(
    db: AsyncSession, *, membership_id: UUID, permission: str
) -> None:
    """Stage one TA permission row; the caller flushes."""
    db.add(
        CourseTaPermission(course_membership_id=membership_id, permission=permission)
    )


async def _delete_ta_permissions(db: AsyncSession, *, membership_id: UUID) -> None:
    await db.execute(
        delete(CourseTaPermission).where(
            CourseTaPermission.course_membership_id == membership_id
        )
    )


async def add_ta_membership(
    db: AsyncSession,
    *,
    course_id: UUID,
    user_id: UUID,
    permissions: Iterable[str],
) -> CourseMembership:
    """Add someone who has never been in the course as a TA."""
    membership = CourseMembership(
        course_id=course_id,
        user_id=user_id,
        role=MEMBERSHIP_TA,
        left_at=None,
    )
    db.add(membership)
    await db.flush()
    for permission in permissions:
        _add_ta_permission(db, membership_id=membership.id, permission=permission)
    await db.flush()
    return membership


async def promote_to_ta(
    db: AsyncSession, membership: CourseMembership, permissions: Iterable[str]
) -> None:
    """Turn an existing membership into a TA one (same row keeps its history).

    A soft-left row (left or removed earlier) rejoins the course as of now.
    """
    membership.role = MEMBERSHIP_TA
    if membership.left_at is not None:
        membership.left_at = None
        membership.joined_at = datetime.now(UTC)
    for permission in permissions:
        _add_ta_permission(db, membership_id=membership.id, permission=permission)
    await db.flush()


async def set_ta_permissions(
    db: AsyncSession, membership: CourseMembership, permissions: Iterable[str]
) -> None:
    """Replace a TA's permissions with ``permissions``."""
    await _delete_ta_permissions(db, membership_id=membership.id)
    for permission in permissions:
        _add_ta_permission(db, membership_id=membership.id, permission=permission)
    await db.flush()


async def remove_ta_from_course(db: AsyncSession, membership: CourseMembership) -> None:
    """Drop a TA's permissions and sessions and remove them from the course.

    Their sessions on this course's topics are deleted. The row becomes a
    soft-left STUDENT membership, the same state as a removed student: the
    teacher can add them back as a student or assign them as a TA again.
    """
    await _delete_ta_permissions(db, membership_id=membership.id)
    course_topics = select(Topic.id).where(Topic.course_id == membership.course_id)
    await db.execute(
        delete(Session).where(
            Session.user_id == membership.user_id,
            Session.topic_id.in_(course_topics),
        )
    )
    membership.role = MEMBERSHIP_STUDENT
    membership.left_at = datetime.now(UTC)
    await db.flush()
