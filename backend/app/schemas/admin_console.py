"""Schemas for the admin console (accounts, courses, AI usage)."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.core.enums import UserRole


class AdminAccountFilter(StrEnum):
    """Account tabs of the admin console.

    ``ADMIN`` lists config-elevated accounts (``SUPER_ADMIN_ACCOUNTS``);
    ``USER`` and ``TEACHER`` exclude them.
    """

    USER = "USER"
    TEACHER = "TEACHER"
    ADMIN = "ADMIN"


class AdminUserListItem(BaseModel):
    id: UUID
    account_id: str
    name: str
    role: UserRole
    is_super_admin: bool
    must_change_password: bool
    # Active memberships (left_at IS NULL) plus courses taught.
    course_count: int
    created_at: datetime


class AdminUserCounts(BaseModel):
    """Accounts per tab that match the current keyword."""

    USER: int
    TEACHER: int
    ADMIN: int


class AdminUserPage(BaseModel):
    items: list[AdminUserListItem]
    total: int
    page: int
    page_size: int
    counts: AdminUserCounts


class AdminUserRenameRequest(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = Field(examples=["New Name"])


class AdminUserCourse(BaseModel):
    course_id: UUID
    course_name: str
    # ``TEACHER`` for instructors, otherwise the membership role.
    course_role: str
    joined_at: datetime | None
    left_at: datetime | None


class AdminUserDetail(AdminUserListItem):
    courses: list[AdminUserCourse]


class AdminPasswordResetResponse(BaseModel):
    # One-time plaintext initial password; only returned on reset.
    password: str = Field(examples=["generated-initial-password"])
    message: str = Field(default="Password reset", examples=["Password reset"])


class AdminPersonRef(BaseModel):
    id: UUID
    account_id: str
    name: str


class AdminCourseListItem(BaseModel):
    id: UUID
    name: str
    creator: AdminPersonRef
    instructors: list[AdminPersonRef]
    student_count: int
    topic_count: int
    created_at: datetime


class AdminCoursePage(BaseModel):
    items: list[AdminCourseListItem]
    total: int
    page: int
    page_size: int


class AdminCourseMember(BaseModel):
    user: AdminPersonRef
    role: str
    joined_at: datetime
    left_at: datetime | None


class AdminCourseTopic(BaseModel):
    id: UUID
    title: str
    stage: str
    session_count: int
    created_at: datetime


class AdminCourseDetail(AdminCourseListItem):
    description: str | None
    invitation_code: str
    members: list[AdminCourseMember]
    topics: list[AdminCourseTopic]


class AdminAiTeacherUsage(BaseModel):
    teacher: AdminPersonRef
    request_count: int
    # Null when any call's usage is unknown (never a false zero).
    total_tokens: int | None
    cost_usd: float | None
    failed_count: int


class AdminAiUsage(BaseModel):
    """This UTC month's AI calls across all teachers.

    Includes server-key and teacher-key calls, attributed to the course owner.
    """

    month: str = Field(examples=["2026-12"])
    updated_at: datetime | None
    request_count: int
    total_tokens: int | None
    cost_usd: float | None
    # Finished calls without a 2xx response (provider errors, timeouts, transport errors).
    failed_count: int
    teacher_count: int
    # Highest cost first.
    teachers: list[AdminAiTeacherUsage]
