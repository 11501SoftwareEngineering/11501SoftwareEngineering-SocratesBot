from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SuperAdminUser, get_db
from app.api.openapi_responses import ADMIN_PASSWORD_RESET_RESPONSES
from app.schemas.admin_console import (
    AdminAccountFilter,
    AdminAiUsage,
    AdminCourseDetail,
    AdminCoursePage,
    AdminPasswordResetResponse,
    AdminUserDetail,
    AdminUserListItem,
    AdminUserPage,
    AdminUserRenameRequest,
)
from app.services import admin_console as admin_console_service

router = APIRouter(prefix="/admin", tags=["admin-console"])

Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Keyword = Annotated[str | None, Query(max_length=128)]

_NOT_FOUND = {404: {"description": "Not found"}}


@router.get("/ai/usage", response_model=AdminAiUsage)
async def read_ai_usage(
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminAiUsage:
    """This UTC month's AI usage: totals, failures and one row per teacher.

    Counts server-key and teacher-key calls, attributed to the course owner.
    """
    return await admin_console_service.read_ai_usage(db)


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
