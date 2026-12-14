from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SuperAdminUser, get_db
from app.api.openapi_responses import (
    ADMIN_COURSE_DELETE_RESPONSES,
    ADMIN_MEMBER_REMOVE_RESPONSES,
    ADMIN_PASSWORD_RESET_RESPONSES,
    ADMIN_USER_CREATE_RESPONSES,
    ADMIN_USER_DELETE_RESPONSES,
)
from app.core.enums import AiUsageStage
from app.schemas.admin_console import (
    AdminAccountFilter,
    AdminAiEventDetail,
    AdminAiEventPage,
    AdminAiTeacherRow,
    AdminCourseDetail,
    AdminCoursePage,
    AdminPasswordResetResponse,
    AdminSessionDetail,
    AdminUserCreateRequest,
    AdminUserCreateResponse,
    AdminUserDetail,
    AdminUserListItem,
    AdminUserPage,
    AdminUserRenameRequest,
    AiEventStatusFilter,
)
from app.services import admin_console as admin_console_service

router = APIRouter(prefix="/admin", tags=["admin-console"])

Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Keyword = Annotated[str | None, Query(max_length=128)]
Day = Annotated[date | None, Query(description="Inclusive Asia/Taipei date")]

_NOT_FOUND = {404: {"description": "Not found"}}


@router.get("/ai/teachers", response_model=list[AdminAiTeacherRow])
async def list_ai_teachers(
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Day = None,
    end: Day = None,
) -> list[AdminAiTeacherRow]:
    """Every teacher's AI calls, tokens, system-key cost, failure rate and last use.

    ``start``/``end`` are inclusive Asia/Taipei dates; omit both for all time.
    Calls are attributed to the course owner, with either key. The cost of a
    teacher's own key is not shown.
    """
    return await admin_console_service.list_ai_teachers(db, start=start, end=end)


@router.get("/ai/events", response_model=AdminAiEventPage)
async def list_ai_events(
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Day = None,
    end: Day = None,
    teacher_id: UUID | None = None,
    course_id: UUID | None = None,
    topic_id: UUID | None = None,
    session_id: UUID | None = None,
    status: AiEventStatusFilter | None = None,
    stage: AiUsageStage | None = None,
    page: Page = 1,
    page_size: PageSize = 20,
) -> AdminAiEventPage:
    """AI calls, newest first; ``stats`` totals every call matching the filters.

    ``course_id`` narrows to one course (calls are attributed to its owner);
    ``topic_id`` to one activity and ``session_id`` to one conversation.
    """
    return await admin_console_service.list_ai_events(
        db,
        start=start,
        end=end,
        teacher_id=teacher_id,
        course_id=course_id,
        topic_id=topic_id,
        session_id=session_id,
        status_filter=status,
        stage=stage,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/ai/events/{eventId}", response_model=AdminAiEventDetail, responses=_NOT_FOUND
)
async def get_ai_event(
    eventId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminAiEventDetail:
    """One AI call with the raw request sent and the response received.

    Credentials are redacted. The raw payload is kept for
    ``retention_days`` days; after that ``payload_expired`` is true. For calls
    on a teacher's own key, tokens, cost and the response's ``usage`` block are
    left out.
    """
    return await admin_console_service.get_ai_event(db, eventId)


@router.get(
    "/sessions/{sessionId}", response_model=AdminSessionDetail, responses=_NOT_FOUND
)
async def get_session(
    sessionId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminSessionDetail:
    """A student's whole conversation, its lookups and the AI calls made for it."""
    return await admin_console_service.get_session_detail(db, sessionId)


@router.get("/users", response_model=AdminUserPage)
async def list_users(
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    role: Annotated[AdminAccountFilter, Query()] = AdminAccountFilter.USER,
    q: Keyword = None,
    page: Page = 1,
    page_size: PageSize = 20,
) -> AdminUserPage:
    """List one account tab, newest first. ``q`` matches account id or name.

    ``ADMIN`` lists config-elevated accounts; ``USER``/``TEACHER`` exclude
    them. ``counts`` gives every tab's number of matches for ``q``.
    """
    return await admin_console_service.list_users(
        db, category=role, q=q, page=page, page_size=page_size
    )


@router.post(
    "/users",
    response_model=AdminUserCreateResponse,
    responses=ADMIN_USER_CREATE_RESPONSES,
)
async def create_user(
    payload: AdminUserCreateRequest,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUserCreateResponse:
    """Create a student (``USER``) or teacher with a generated initial password.

    The account must change the password on first login. The plaintext
    password is returned only in this response.
    """
    return await admin_console_service.create_user(db, payload)


@router.get("/users/{userId}", response_model=AdminUserDetail, responses=_NOT_FOUND)
async def get_user(
    userId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUserDetail:
    """One account with the courses it teaches or has joined."""
    return await admin_console_service.get_user_detail(db, userId)


@router.patch(
    "/users/{userId}",
    response_model=AdminUserListItem,
    responses={
        **_NOT_FOUND,
        403: {"description": "Target is a config-elevated admin"},
    },
)
async def rename_user(
    userId: UUID,
    payload: AdminUserRenameRequest,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUserListItem:
    """Rename a student or teacher."""
    return await admin_console_service.rename_user(db, userId, payload)


@router.post(
    "/users/{userId}/reset-password",
    response_model=AdminPasswordResetResponse,
    responses=ADMIN_PASSWORD_RESET_RESPONSES,
)
async def reset_user_password(
    userId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminPasswordResetResponse:
    """Reset a student or teacher password; they must change it on next login."""
    return await admin_console_service.reset_user_password(db, userId)


@router.delete(
    "/users/{userId}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ADMIN_USER_DELETE_RESPONSES,
)
async def delete_user(
    userId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a student or teacher (204, no body).

    A student's conversations, reports and course memberships are deleted; a
    teacher's courses are deleted. Topics they created in other people's
    courses move to that course's creator.
    """
    await admin_console_service.delete_user(db, userId)


@router.get("/courses", response_model=AdminCoursePage)
async def list_courses(
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Keyword = None,
    page: Page = 1,
    page_size: PageSize = 20,
) -> AdminCoursePage:
    """List all courses, newest first. ``q`` matches the course name."""
    return await admin_console_service.list_courses(
        db, q=q, page=page, page_size=page_size
    )


@router.get(
    "/courses/{courseId}", response_model=AdminCourseDetail, responses=_NOT_FOUND
)
async def get_course(
    courseId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminCourseDetail:
    """One course with its instructors, members and topics."""
    return await admin_console_service.get_course_detail(db, courseId)


@router.delete(
    "/courses/{courseId}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ADMIN_COURSE_DELETE_RESPONSES,
)
async def delete_course(
    courseId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a course with its topics, conversations and members (204)."""
    await admin_console_service.delete_course(db, courseId)


@router.delete(
    "/courses/{courseId}/members/{userId}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ADMIN_MEMBER_REMOVE_RESPONSES,
)
async def remove_course_member(
    courseId: UUID,
    userId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Remove an active student or TA from a course (204).

    Same as the teacher removing them: a student keeps their conversations
    and shows as left; a TA loses their permissions and conversations in the
    course. Neither can rejoin with the invite code.
    """
    await admin_console_service.remove_course_member(db, courseId, userId)
