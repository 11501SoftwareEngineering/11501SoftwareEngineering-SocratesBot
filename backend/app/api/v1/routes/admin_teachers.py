from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SuperAdminUser, get_db
from app.api.openapi_responses import TEACHER_CREATE_RESPONSES
from app.schemas.admin import (
    TeacherCreateRequest,
    TeacherCreateResponse,
)
from app.services import admin_teachers as admin_teachers_service

router = APIRouter(prefix="/admin/teachers", tags=["admin-teachers"])


@router.post(
    "",
    response_model=TeacherCreateResponse,
    responses=TEACHER_CREATE_RESPONSES,
)
async def create_teacher(
    payload: TeacherCreateRequest,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TeacherCreateResponse:
    """Create a teacher with ``must_change_password=true``.

    Raises:
        HTTPException: 400 if the account already exists or the name is reserved.
    """
    return await admin_teachers_service.create_teacher(db, payload)


@router.delete(
    "/{teacherId}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_teacher(
    teacherId: UUID,
    _admin: SuperAdminUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a teacher by user UUID (204, no body)."""
    await admin_teachers_service.delete_teacher(db, teacherId)
