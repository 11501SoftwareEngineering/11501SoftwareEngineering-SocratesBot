"""Admin console: accounts (create, rename, reset, delete), courses (view,
remove members, delete) and AI usage."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authz import is_reserved_super_admin_account, is_super_admin
from app.core.enums import UserRole
from app.core.security import generate_initial_password
from app.core.yaml_config import yaml_config
from app.crud import admin_console as admin_crud
from app.crud import auth, user
from app.crud import course as course_crud
from app.schemas.admin_console import (
    AdminAccountFilter,
    AdminAiTeacherUsage,
    AdminAiUsage,
    AdminCourseDetail,
    AdminCourseListItem,
    AdminCourseMember,
    AdminCoursePage,
    AdminCourseTopic,
    AdminPasswordResetResponse,
    AdminPersonRef,
    AdminUserCounts,
    AdminUserCourse,
    AdminUserCreateRequest,
    AdminUserCreateResponse,
    AdminUserDetail,
    AdminUserListItem,
    AdminUserPage,
    AdminUserRenameRequest,
)

_RESETTABLE_ROLES = {UserRole.USER.value, UserRole.TEACHER.value}


def _sum_or_none(values) -> int | float | None:
    """Sum known values; ``None`` if any is unknown (never a false zero)."""
    values = list(values)
    if any(v is None for v in values):
        return None
    return sum(values)


def _is_failed(row) -> bool:
    if row.finished_at is None:  # still running
        return False
    return row.http_status is None or not 200 <= row.http_status < 300


def _usage_totals(rows) -> dict:
    cost = _sum_or_none(row.cost_usd for row in rows)
    return {
        "request_count": len(rows),
        "total_tokens": _sum_or_none(row.total_tokens for row in rows),
        "cost_usd": None if cost is None else float(cost),
        "failed_count": sum(1 for row in rows if _is_failed(row)),
    }


async def read_ai_usage(db: AsyncSession) -> AdminAiUsage:
    """This UTC month's AI usage: system totals plus one row per teacher.

    Covers both server-key and teacher-key calls; each call is attributed to
    the course owner.
    """
    now = datetime.now(UTC)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    rows = await admin_crud.list_ai_usage_events(db, start=start, end=end)
    by_teacher: dict[UUID, list] = {}
    for row in rows:
        by_teacher.setdefault(row.teacher_id, []).append(row)
    people = await admin_crud.get_people(db, list(by_teacher))
    teachers = [
        AdminAiTeacherUsage(
            teacher=_person(people[teacher_id]), **_usage_totals(teacher_rows)
        )
        for teacher_id, teacher_rows in by_teacher.items()
        if teacher_id in people
    ]
    # Highest (known) cost first, then most requests.
    teachers.sort(key=lambda t: (-(t.cost_usd or 0), -t.request_count))
    return AdminAiUsage(
        month=start.strftime("%Y-%m"),
        updated_at=max(
            (row.finished_at or row.started_at for row in rows), default=None
        ),
        teacher_count=len(teachers),
        teachers=teachers,
        **_usage_totals(rows),
    )


def _user_item(row: admin_crud.UserRow) -> AdminUserListItem:
    return AdminUserListItem(
        id=row.id,
        account_id=row.account_id,
        name=row.name,
        role=UserRole(row.role),
        is_super_admin=is_reserved_super_admin_account(row.account_id),
        must_change_password=row.must_change_password,
        course_count=row.course_count,
        created_at=row.created_at,
    )


async def list_users(
    db: AsyncSession,
    *,
    category: AdminAccountFilter,
    q: str | None,
    page: int,
    page_size: int,
) -> AdminUserPage:
    """Return one page of one account tab, with per-tab counts."""
    rows, total, counts = await admin_crud.list_users(
        db,
        category=category.value,
        super_admin_accounts=list(yaml_config.SUPER_ADMIN_ACCOUNTS),
        q=q.strip() if q else None,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return AdminUserPage(
        items=[_user_item(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        counts=AdminUserCounts(**counts),
    )


async def get_user_detail(db: AsyncSession, user_id: UUID) -> AdminUserDetail:
    """Return one account with its courses.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    row = await admin_crud.get_user(db, user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    courses = await admin_crud.list_user_courses(db, user_id)
    return AdminUserDetail(
        **_user_item(row).model_dump(),
        courses=[
            AdminUserCourse(
                course_id=c.course_id,
                course_name=c.course_name,
                course_role=c.course_role,
                joined_at=c.joined_at,
                left_at=c.left_at,
            )
            for c in courses
        ],
    )


async def reset_user_password(
    db: AsyncSession, user_id: UUID
) -> AdminPasswordResetResponse:
    """Reset a student or teacher password to a new generated one.

    Sets ``must_change_password=true`` and revokes the user's refresh tokens.
    The plaintext password is returned once.

    Raises:
        HTTPException: 404 if the user does not exist; 403 if the target is a
            config-elevated admin.
    """
    target = await user.get_user_by_id(db, user_id)
    if target is None or target.role not in _RESETTABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if is_super_admin(target):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot reset elevated admin account password",
        )
    initial_password = generate_initial_password()
    await user.update_password(
        db,
        target,
        new_password=initial_password,
        must_change_password=True,
    )
    await auth.revoke_all_for_user(db, target.id)
    return AdminPasswordResetResponse(password=initial_password)


async def rename_user(
    db: AsyncSession, user_id: UUID, payload: AdminUserRenameRequest
) -> AdminUserListItem:
    """Change a student's or teacher's display name.

    Raises:
        HTTPException: 404 if the user does not exist; 403 if the target is a
            config-elevated admin.
    """
    target = await admin_crud.get_user(db, user_id)
    if target is None or target.role not in _RESETTABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if is_reserved_super_admin_account(target.account_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot rename elevated admin account",
        )
    stored = await admin_crud.update_user_name(db, user_id, payload.name)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    return _user_item(replace(target, name=stored))


async def create_user(
    db: AsyncSession, payload: AdminUserCreateRequest
) -> AdminUserCreateResponse:
    """Create a student or teacher with a generated initial password.

    Sets ``must_change_password=true``. The plaintext password is returned
    once so the admin can hand it over.

    Raises:
        HTTPException: 400 if the account is reserved or already exists.
    """
    if is_reserved_super_admin_account(payload.account_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account name reserved",
        )
    if await user.get_user_by_account(db, payload.account_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account already exists",
        )
    initial_password = generate_initial_password()
    try:
        created = await user.create_user(
            db,
            account_id=payload.account_id,
            name=payload.name,
            password=initial_password,
            role=UserRole(payload.role.value),
            must_change_password=True,
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account already exists",
        ) from None
    return AdminUserCreateResponse(
        account_id=created.account_id,
        name=created.name,
        role=UserRole(created.role),
        password=initial_password,
    )


async def delete_user(db: AsyncSession, user_id: UUID) -> None:
    """Delete a student or teacher and the data they own.

    Students lose their conversations, reports and course memberships;
    teachers lose the courses they created. See ``crud.user.delete_user``.

    Raises:
        HTTPException: 404 if the user does not exist; 403 if the target is a
            config-elevated admin.
    """
    target = await user.get_user_by_id(db, user_id)
    if target is None or target.role not in _RESETTABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if is_super_admin(target):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete elevated admin account",
        )
    await user.delete_user(db, target)


def _course_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Course not found"
    )


async def delete_course(db: AsyncSession, course_id: UUID) -> None:
    """Hard-delete any course; topics, sessions and members cascade.

    Raises:
        HTTPException: 404 if the course does not exist.
    """
    course = await course_crud.get_course_by_id(db, course_id)
    if course is None:
        raise _course_not_found()
    try:
        await course_crud.delete_course(db, course)
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def remove_course_member(
    db: AsyncSession, course_id: UUID, user_id: UUID
) -> None:
    """Remove an active student or TA from a course, as the teacher would.

    Students are soft-removed (``left_at`` set; their conversations stay).
    TAs lose their permissions and their sessions in this course, then end up
    soft-removed like a student (same as revoking the TA).

    Raises:
        HTTPException: 404 if the course does not exist or the user is not an
            active member.
    """
    if await course_crud.get_course_by_id(db, course_id) is None:
        raise _course_not_found()
    try:
        membership = await course_crud.get_active_membership(
            db, course_id=course_id, user_id=user_id, for_update=True
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Member not found"
            )
        if membership.role == course_crud.MEMBERSHIP_TA:
            await course_crud.remove_ta_from_course(db, membership)
        else:
            await course_crud.soft_delete_student_membership_by_ids(
                db, course_id=course_id, user_id=user_id
            )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


def _person(row: admin_crud.PersonRow) -> AdminPersonRef:
    return AdminPersonRef(id=row.id, account_id=row.account_id, name=row.name)


def _course_item(row: admin_crud.CourseRow) -> AdminCourseListItem:
    return AdminCourseListItem(
        id=row.id,
        name=row.name,
        creator=_person(row.creator),
        instructors=[_person(p) for p in row.instructors],
        student_count=row.student_count,
        topic_count=row.topic_count,
        created_at=row.created_at,
    )


async def list_courses(
    db: AsyncSession,
    *,
    q: str | None,
    page: int,
    page_size: int,
) -> AdminCoursePage:
    """Return one page of courses, optionally filtered by name."""
    rows, total = await admin_crud.list_courses(
        db,
        q=q.strip() if q else None,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return AdminCoursePage(
        items=[_course_item(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_course_detail(db: AsyncSession, course_id: UUID) -> AdminCourseDetail:
    """Return one course with its members and topics.

    Raises:
        HTTPException: 404 if the course does not exist.
    """
    row = await admin_crud.get_course(db, course_id)
    if row is None:
        raise _course_not_found()
    members = await admin_crud.list_course_members(db, course_id)
    topics = await admin_crud.list_course_topics(db, course_id)
    return AdminCourseDetail(
        **_course_item(row).model_dump(),
        description=row.description,
        invitation_code=row.invitation_code,
        members=[
            AdminCourseMember(
                user=_person(m.user),
                role=m.role,
                joined_at=m.joined_at,
            )
            for m in members
        ],
        topics=[
            AdminCourseTopic(
                id=t.id,
                title=t.title,
                stage=t.stage,
                session_count=t.session_count,
                created_at=t.created_at,
            )
            for t in topics
        ],
    )
