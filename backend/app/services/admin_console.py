"""Admin console: accounts (create, rename, reset, delete), courses (view,
remove members, delete), AI teacher usage, AI events with their raw payloads,
and the conversations they belong to."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authz import is_reserved_super_admin_account, is_super_admin
from app.core.config import settings
from app.core.enums import AiUsageStage, AiUsageStatus, UserRole
from app.core.security import generate_initial_password
from app.core.yaml_config import yaml_config
from app.crud import admin_console as admin_crud
from app.crud import auth, user
from app.crud import course as course_crud
from app.schemas.admin_console import (
    AdminAccountFilter,
    AdminAiEvent,
    AdminAiEventDetail,
    AdminAiEventPage,
    AdminAiEventStats,
    AdminAiTeacherRow,
    AdminCourseDetail,
    AdminCourseListItem,
    AdminCourseMember,
    AdminCoursePage,
    AdminCourseRef,
    AdminCourseTopic,
    AdminPasswordResetResponse,
    AdminPersonRef,
    AdminSessionDetail,
    AdminSessionLookup,
    AdminSessionMessage,
    AdminTopicRef,
    AdminUserCounts,
    AdminUserCourse,
    AdminUserCreateRequest,
    AdminUserCreateResponse,
    AdminUserDetail,
    AdminUserListItem,
    AdminUserPage,
    AdminUserRenameRequest,
    AiEventStatusFilter,
)

_RESETTABLE_ROLES = {UserRole.USER.value, UserRole.TEACHER.value}


_TAIPEI = ZoneInfo("Asia/Taipei")


def _day_range(
    start: date | None, end: date | None
) -> tuple[datetime | None, datetime | None]:
    """Inclusive Taipei calendar days as ``[start, end)`` instants."""
    if start is not None and end is not None and start > end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="start must not be after end",
        )
    lower = None if start is None else datetime.combine(start, time(), _TAIPEI)
    # date.max has no next day: leave the range open instead of overflowing
    upper = (
        None
        if end is None or end == date.max
        else datetime.combine(end + timedelta(days=1), time(), _TAIPEI)
    )
    return lower, upper


def _usd(value) -> float | None:
    return None if value is None else float(value)


def _is_server(row: admin_crud.AiEventRow) -> bool:
    return row.credential_source == "server"


def _ai_event(row: admin_crud.AiEventRow) -> AdminAiEvent:
    return AdminAiEvent(
        id=row.id,
        started_at=row.started_at,
        teacher=AdminPersonRef(
            id=row.teacher_id,
            account_id=row.teacher_account_id,
            name=row.teacher_name,
        ),
        course=None
        if row.course_id is None or row.course_name is None
        else AdminCourseRef(id=row.course_id, name=row.course_name),
        topic=None
        if row.topic_id is None or row.topic_title is None
        else AdminTopicRef(id=row.topic_id, title=row.topic_title),
        session_id=row.session_id,
        stage=AiUsageStage(row.stage),
        task=row.task,
        model_id=row.model_id,
        credential_source=row.credential_source,
        status=AiUsageStatus(row.status),
        error_reason=row.error_reason,
        http_status=row.http_status,
        latency_ms=row.latency_ms,
        # A teacher's own-key usage stays private to the teacher.
        total_tokens=row.total_tokens,
        # What a teacher spends on their own key stays private to them.
        cost_usd=_usd(row.cost_usd) if _is_server(row) else None,
        has_payload=row.has_payload,
    )


# Any JSON field whose name mentions cost (``cost``, ``upstream_inference_cost``...).
_COST_FIELD = re.compile(
    r'("[A-Za-z_]*cost[A-Za-z_]*"\s*:\s*)(-?[0-9][0-9.eE+-]*|"[^"]*")'
)


def _without_cost(response_text: str | None) -> str | None:
    """Drop what an own-key call cost from its raw response; tokens stay.

    OpenRouter reports it in ``usage.cost`` and ``usage.cost_details``. Text
    that is not JSON (cut off at the size limit, an error page) has every
    cost-like field blanked instead.
    """
    if response_text is None:
        return None
    try:
        body = json.loads(response_text)
    except ValueError:
        return _COST_FIELD.sub(r"\1null", response_text)
    usage = body.get("usage") if isinstance(body, dict) else None
    if not isinstance(usage, dict):
        return response_text
    usage.pop("cost", None)
    usage.pop("cost_details", None)
    return json.dumps(body, ensure_ascii=False)


async def get_ai_event(db: AsyncSession, event_id: UUID) -> AdminAiEventDetail:
    """One AI call with its raw request and response.

    Raises:
        HTTPException: 404 if the call does not exist.
    """
    found = await admin_crud.get_ai_event(db, event_id)
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="AI event not found"
        )
    row, payload = found
    response_text = None if payload is None else payload.response_text
    return AdminAiEventDetail(
        **_ai_event(row).model_dump(),
        request_json=None if payload is None else payload.request_json,
        response_text=response_text
        if _is_server(row)
        else _without_cost(response_text),
        response_truncated=False if payload is None else payload.response_truncated,
        payload_expired=payload is None,
        retention_days=settings.AI_PAYLOAD_RETENTION_DAYS,
    )


async def get_session_detail(db: AsyncSession, session_id: UUID) -> AdminSessionDetail:
    """A student's conversation with its lookups and AI calls.

    Raises:
        HTTPException: 404 if the conversation does not exist.
    """
    row = await admin_crud.get_session(db, session_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Session not found"
        )
    messages = await admin_crud.list_session_messages(db, session_id)
    lookups = await admin_crud.list_session_lookups(db, session_id)
    events = await admin_crud.list_session_ai_events(db, session_id)
    return AdminSessionDetail(
        id=row.id,
        student=AdminPersonRef(
            id=row.student_id, account_id=row.student_account_id, name=row.student_name
        ),
        course=AdminCourseRef(id=row.course_id, name=row.course_name),
        topic=AdminTopicRef(id=row.topic_id, title=row.topic_title),
        status=row.status,
        outcome=row.outcome,
        goal_reached=row.goal_reached,
        ending_reason=row.ending_reason,
        started_at=row.started_at,
        completed_at=row.completed_at,
        ended_at=row.ended_at,
        messages=[
            AdminSessionMessage(
                id=m.id, sender=m.sender, content=m.content, created_at=m.created_at
            )
            for m in messages
        ],
        lookups=[
            AdminSessionLookup(
                id=m.id,
                sender=m.sender,
                content=m.content,
                quote=m.quote,
                created_at=m.created_at,
            )
            for m in lookups
        ],
        ai_events=[_ai_event(e) for e in events],
    )


def _failure_rate(failed: int, completed: int) -> float | None:
    return failed / completed if completed else None


async def list_ai_teachers(
    db: AsyncSession, *, start: date | None = None, end: date | None = None
) -> list[AdminAiTeacherRow]:
    """Every teacher with their AI usage in range; no range means all time."""
    lower, upper = _day_range(start, end)
    rows = await admin_crud.list_ai_teacher_usage(db, start=lower, end=upper)
    return [
        AdminAiTeacherRow(
            teacher=AdminPersonRef(
                id=row.teacher_id, account_id=row.account_id, name=row.name
            ),
            api_key_configured=row.api_key_configured,
            request_count=row.request_count,
            total_tokens=row.total_tokens,
            server_cost_usd=_usd(row.server_cost_usd),
            failed_count=row.failed_count,
            failure_rate=_failure_rate(row.failed_count, row.completed_count),
            last_used_at=row.last_used_at,
        )
        for row in rows
    ]


async def list_ai_events(
    db: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    teacher_id: UUID | None = None,
    course_id: UUID | None = None,
    topic_id: UUID | None = None,
    session_id: UUID | None = None,
    status_filter: AiEventStatusFilter | None = None,
    stage: AiUsageStage | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminAiEventPage:
    """Paginated AI calls, newest first, with totals that follow the filters."""
    lower, upper = _day_range(start, end)
    rows, stats = await admin_crud.list_ai_events(
        db,
        start=lower,
        end=upper,
        teacher_id=teacher_id,
        course_id=course_id,
        topic_id=topic_id,
        session_id=session_id,
        status=None if status_filter is None else status_filter.value,
        stage=None if stage is None else stage.value,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return AdminAiEventPage(
        items=[_ai_event(row) for row in rows],
        total=stats.request_count,
        page=page,
        page_size=page_size,
        stats=AdminAiEventStats(
            request_count=stats.request_count,
            teacher_tokens=stats.teacher_tokens,
            server_tokens=stats.server_tokens,
            server_cost_usd=_usd(stats.server_cost_usd),
            failed_count=stats.failed_count,
            failure_rate=_failure_rate(stats.failed_count, stats.completed_count),
        ),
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
    return _user_item(stored)


async def create_user(
    db: AsyncSession, payload: AdminUserCreateRequest
) -> AdminUserCreateResponse:
    """Create a student or teacher with a generated initial password.

    Sets ``must_change_password=true``. The plaintext password is returned
    once so the admin can hand it over. Duplicate accounts are caught by the
    unique constraint on ``account_id`` in the same insert, so concurrent
    requests cannot both succeed.

    Raises:
        HTTPException: 400 if the account is reserved or already exists.
    """
    if is_reserved_super_admin_account(payload.account_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account name reserved",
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
