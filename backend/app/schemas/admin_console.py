"""Schemas for the admin console (accounts, courses, AI usage and events)."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.core.enums import AiUsageStage, AiUsageStatus, UserRole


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


class AdminCreatableRole(StrEnum):
    """Roles the admin console can create: students and teachers."""

    USER = "USER"
    TEACHER = "TEACHER"


class AdminUserCreateRequest(BaseModel):
    account_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ] = Field(examples=["teacher1"])
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = Field(examples=["Teacher One"])
    role: AdminCreatableRole = Field(examples=[AdminCreatableRole.TEACHER])


class AdminUserCreateResponse(BaseModel):
    account_id: str = Field(examples=["teacher1"])
    name: str = Field(examples=["Teacher One"])
    role: UserRole = Field(examples=[UserRole.TEACHER])
    # One-time plaintext initial password; only returned on create.
    password: str = Field(examples=["generated-initial-password"])
    message: str = Field(default="User created", examples=["User created"])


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
    """A current student or TA; members who left are not listed."""

    user: AdminPersonRef
    role: str
    joined_at: datetime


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


class AiEventStatusFilter(StrEnum):
    """Event list status filter; ``pending`` calls only show without a filter."""

    SUCCESS = "success"
    FAILED = "failed"


class AdminCourseRef(BaseModel):
    id: UUID
    name: str


class AdminTopicRef(BaseModel):
    id: UUID
    title: str


class AdminAiTeacherRow(BaseModel):
    """One teacher's AI calls in the requested range (course-owner attribution)."""

    teacher: AdminPersonRef
    # Whether the teacher has saved their own API key.
    api_key_configured: bool
    request_count: int
    # Tokens cover every key; cost covers system-key calls only (what a teacher
    # spends on their own key is not shown to admins). Null when a successful
    # call's value is unknown (never a false zero); failed calls without usage
    # count as 0.
    total_tokens: int | None
    server_cost_usd: float | None
    failed_count: int
    # failed / (success + failed); null when nothing has finished.
    failure_rate: float | None
    last_used_at: datetime | None


class AdminAiEvent(BaseModel):
    id: UUID
    started_at: datetime
    teacher: AdminPersonRef
    course: AdminCourseRef | None
    # The activity the call served; null for calls before the link was recorded
    # or after the activity was deleted.
    topic: AdminTopicRef | None
    # The student's conversation, for dialogue and report calls.
    session_id: UUID | None
    stage: AiUsageStage
    task: str
    model_id: str
    credential_source: str = Field(examples=["server", "teacher"])
    status: AiUsageStatus
    # Our reason code, e.g. ``http_429``, ``timeout``, ``schema_validation``.
    error_reason: str | None
    http_status: int | None
    latency_ms: int | None
    total_tokens: int | None
    # Null for calls on the teacher's own key (private to the teacher).
    cost_usd: float | None
    # Whether the raw request/response is still kept (see AdminAiEventDetail).
    has_payload: bool


class AdminAiEventStats(BaseModel):
    """Totals over every event matching the filters (not just this page)."""

    request_count: int
    # Tokens on the teachers' own keys and on the system key.
    teacher_tokens: int | None
    server_tokens: int | None
    # System-key calls only.
    server_cost_usd: float | None
    failed_count: int
    failure_rate: float | None


class AdminAiEventPage(BaseModel):
    items: list[AdminAiEvent]
    total: int
    page: int
    page_size: int
    stats: AdminAiEventStats


class AdminAiEventDetail(AdminAiEvent):
    """One AI call with what was sent to and returned by the provider.

    Credentials are redacted. The raw payload is deleted after
    ``AI_PAYLOAD_RETENTION_DAYS``; then ``payload_expired`` is true and the
    payload fields are null.
    """

    request_json: dict | None
    response_text: str | None
    response_truncated: bool
    payload_expired: bool
    retention_days: int


class AdminSessionMessage(BaseModel):
    id: UUID
    sender: str = Field(examples=["student", "ai"])
    content: str
    created_at: datetime


class AdminSessionLookup(AdminSessionMessage):
    """A lookup question or answer; ``quote`` is the dialogue text it refers to."""

    quote: str | None


class AdminSessionDetail(BaseModel):
    """A student's conversation, its lookups and the AI calls made for it."""

    id: UUID
    student: AdminPersonRef
    course: AdminCourseRef
    topic: AdminTopicRef
    status: str
    outcome: str
    goal_reached: bool
    ending_reason: str | None
    started_at: datetime
    completed_at: datetime | None
    ended_at: datetime | None
    messages: list[AdminSessionMessage]
    lookups: list[AdminSessionLookup]
    ai_events: list[AdminAiEvent]
