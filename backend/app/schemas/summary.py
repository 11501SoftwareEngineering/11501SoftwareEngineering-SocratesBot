"""Response shapes for the class summary draft and the published read."""

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_STAGE = "setup | conversation | summary"
_SUMMARY_STATUS = "draft | reviewed | published | withdrawn"
_PREPARATION = "pending | processing | ready | failed"
GUIDANCE_LIMIT = 2000
# A model reply can be longer than a teacher turn (max_output_tokens 1500 is
# about 6000 English characters). The panel sends earlier replies back, so this
# must stay at least as large as the cap on the reply we return.
DISCUSSION_REPLY_LIMIT = 8000
DISCUSSION_TURN_LIMIT = 20

_GROUP = {
    "name": "Teacher stays in the loop",
    "conditions": "The student keeps a person responsible for the answer.",
    "count": 12,
    "percentage": 60,
    "report_ids": ["44444444-4444-4444-4444-444444444444"],
}
_DRAFT = {
    "summary_id": "55555555-5555-5555-5555-555555555555",
    "version": 1,
    "summary_status": "draft",
    "overview": "The class compared two accounts of who should decide.",
    "viewpoint_summary": "Most students kept the teacher responsible.",
    "denominator": 20,
    "groups": [_GROUP],
    "ungrouped_report_ids": ["66666666-6666-6666-6666-666666666666"],
}
_PUBLISHED = {
    "overview": _DRAFT["overview"],
    "viewpoint_summary": _DRAFT["viewpoint_summary"],
    "groups": [
        {
            "name": _GROUP["name"],
            "conditions": _GROUP["conditions"],
            "count": _GROUP["count"],
            "percentage": _GROUP["percentage"],
        }
    ],
    "ungrouped_count": 1,
    "ungrouped_percentage": 5,
    "denominator": 20,
}


class SummaryGroup(BaseModel):
    name: str
    conditions: str
    reasons: list[str] = Field(default_factory=list)
    count: int
    percentage: int | float
    internal_differences: list[str] = Field(default_factory=list)
    report_ids: list[str]


class ClassSummaryDraft(BaseModel):
    summary_id: str
    version: int = Field(
        description="For an unpublished draft, the version it gets when published."
    )
    summary_status: str = Field(description=_SUMMARY_STATUS)
    overview: str
    viewpoint_summary: str
    discussion_questions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    denominator: int
    groups: list[SummaryGroup]
    ungrouped_report_ids: list[str]
    teacher_guidance: str | None = Field(
        default=None,
        description="The teacher's regrouping request that produced this version, if any.",
    )


class PublicSummaryGroup(BaseModel):
    name: str
    conditions: str
    reasons: list[str] = Field(default_factory=list)
    count: int
    percentage: int | float


class PublicSummary(BaseModel):
    overview: str
    viewpoint_summary: str
    discussion_questions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    groups: list[PublicSummaryGroup]
    ungrouped_count: int
    ungrouped_percentage: int | float
    denominator: int


class TeacherSummaryResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "topic_status": "summary",
                "published_version": 1,
                "published_versions": [1],
                "summary": _DRAFT,
                "preparation_status": "ready",
            }
        }
    )

    topic_status: str = Field(description=_STAGE)
    published_version: int | None = None
    published_versions: list[int] = Field(
        default_factory=list,
        description="Every version that was ever published, newest first.",
    )
    summary: ClassSummaryDraft | None = None
    preparation_status: str | None = Field(default=None, description=_PREPARATION)


class SummaryDraftResponse(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"summary": _DRAFT}})

    summary: ClassSummaryDraft


class SummaryStatusResponse(BaseModel):
    version: int | None = None
    summary_status: str = Field(description=_SUMMARY_STATUS)
    message: str


class ReviewSummaryResponse(SummaryStatusResponse):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "version": 1,
                "summary_status": "reviewed",
                "message": "Summary reviewed",
            }
        }
    )


class PublishSummaryResponse(SummaryStatusResponse):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "version": 1,
                "summary_status": "published",
                "message": "Summary published",
            }
        }
    )


class WithdrawSummaryResponse(SummaryStatusResponse):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "summary_status": "withdrawn",
                "message": "Summary withdrawn",
            }
        }
    )


class PublishedSummaryResponse(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"summary": _PUBLISHED}})

    summary: PublicSummary | None = None


class EndConversationRequest(BaseModel):
    confirm_open_dialogues: bool = False


class ConversationStatusResponse(BaseModel):
    topic_id: UUID
    topic_status: str
    open_dialogue_count: int
    stage2_closed: bool
    confirmation_required: bool
    ended_dialogue_count: int = 0
    preparation_status: str | None = None


def _stripped(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("text is blank")
    return cleaned


class StartSummaryRequest(BaseModel):
    """Optional body for POST /summary. Without guidance it regenerates as before."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "guidance": "Merge the two groups that both keep the teacher responsible."
            }
        }
    )

    guidance: str | None = Field(default=None, max_length=GUIDANCE_LIMIT)

    @field_validator("guidance")
    @classmethod
    def strip_guidance(cls, value: str | None) -> str | None:
        return _stripped(value)


class SummaryDiscussionMessage(BaseModel):
    role: Literal["teacher", "assistant"]
    content: str = Field(
        min_length=1,
        max_length=DISCUSSION_REPLY_LIMIT,
        description=(
            f"Teacher turns allow {GUIDANCE_LIMIT} characters; assistant turns "
            f"are earlier replies and allow {DISCUSSION_REPLY_LIMIT}."
        ),
    )

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        return _stripped(value) or ""

    @model_validator(mode="after")
    def teacher_turn_fits(self) -> Self:
        if self.role == "teacher" and len(self.content) > GUIDANCE_LIMIT:
            raise ValueError(
                f"a teacher message must be at most {GUIDANCE_LIMIT} characters"
            )
        return self


class SummaryDiscussionRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "messages": [
                    {
                        "role": "teacher",
                        "content": "Groups 2 and 3 look the same to me. Why are they separate?",
                    }
                ]
            }
        }
    )

    messages: list[SummaryDiscussionMessage] = Field(
        min_length=1, max_length=DISCUSSION_TURN_LIMIT
    )

    @model_validator(mode="after")
    def ends_with_teacher(self) -> Self:
        if self.messages[-1].role != "teacher":
            raise ValueError("the last message must come from the teacher")
        return self


class SummaryDiscussionResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "version": 2,
                "reply": "Both groups keep the teacher responsible, but one group relies on fairness and the other on safety.",
                "regroup_instruction": "Merge the two groups that keep the teacher responsible and describe the fairness and safety reasons as internal differences.",
            }
        }
    )

    version: int = Field(description="The summary version that was discussed.")
    reply: str
    regroup_instruction: str | None = Field(
        default=None,
        description="A ready-to-send guidance for POST /summary, or null when there is no concrete regrouping yet.",
    )
