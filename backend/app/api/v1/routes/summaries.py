"""Class summary draft, review, and published read."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ActiveUser, TeacherUser, get_db, limit_teacher_ai
from app.api.openapi_responses import (
    SUMMARY_PUBLISH_RESPONSES,
    TEACHER_AI_RATE_LIMITED_RESPONSE,
    json_detail_example,
)
from app.schemas.summary import (
    ConversationStatusResponse,
    EndConversationRequest,
    PublishedSummaryResponse,
    PublishSummaryResponse,
    ReviewSummaryResponse,
    StartSummaryRequest,
    SummaryDiscussionRequest,
    SummaryDiscussionResponse,
    SummaryDraftResponse,
    TeacherSummaryResponse,
    WithdrawSummaryResponse,
)
from app.services import summaries as summary_service
from app.services import summary_discussion

router = APIRouter(tags=["summaries"])


SummaryItems = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=8000)]], Field(max_length=50)
]


class SummaryTextRequest(BaseModel):
    overview: str = Field(min_length=1, max_length=8000)
    viewpoint_summary: str = Field(min_length=1, max_length=8000)
    # Omitted sections keep their stored items.
    discussion_questions: SummaryItems | None = None
    limitations: SummaryItems | None = None
    group_reasons: list[SummaryItems] | None = Field(
        default=None, max_length=50, description="In the same order as the groups."
    )

    def section_edits(self) -> dict[str, Any]:
        return self.model_dump(
            exclude={"overview", "viewpoint_summary"}, exclude_none=True
        )


@router.post(
    "/topics/{topicId}/summary",
    responses={
        200: {
            "description": "Queued or reused background synthesis; poll GET on the same path.",
            "content": {
                "application/json": {
                    "example": {
                        "topic_status": "conversation",
                        "published_version": None,
                        "published_versions": [],
                        "summary": None,
                        "preparation_status": "pending",
                    }
                }
            },
        },
        400: json_detail_example(
            "Topic still in setup or no eligible ready cohort.",
            "Topic is still in setup",
        ),
        403: {"description": "Teacher role and course instructor membership required."},
        404: {"description": "Topic not found."},
        409: {
            "description": "End all dialogues, wait for every eligible report, or regenerate incompatible native reports before synthesis."
        },
        413: json_detail_example(
            "Report count, payload or model request budget exceeded.",
            "Stage3 supports at most 50 reports per topic",
        ),
    },
)
async def start_summary(
    topicId: UUID,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    payload: StartSummaryRequest | None = None,
) -> TeacherSummaryResponse:
    """Queue native synthesis after all dialogues end and eligible reports are ready.

    Returns pending before inference; GET exposes processing/ready/failed.
    Provider or validation failures after enqueue are job failures, not a later
    HTTP error on this POST. Existing published content remains available.
    The body is optional: ``guidance`` asks the model to regroup the latest
    draft the teacher's way (usually a ``regroup_instruction`` from
    POST /summary/discuss). The new draft carries it as ``teacher_guidance``.
    The result replaces an unpublished draft; a published version is kept.
    """
    return await summary_service.start_summary(
        db,
        teacher=teacher,
        topic_id=topicId,
        guidance=payload.guidance if payload else None,
    )


@router.post(
    "/topics/{topicId}/summary/discuss",
    dependencies=[Depends(limit_teacher_ai)],
    responses={
        400: json_detail_example(
            "Topic is not in the summary stage.",
            "Class summary is not ready for discussion",
        ),
        403: {"description": "Teacher role and course instructor membership required."},
        404: {"description": "Topic or summary not found."},
        409: {
            "description": "Personal reports no longer match the class summary input, or the course creator has no API key."
        },
        413: json_detail_example(
            "The latest turn alone exceeds the model budget.",
            "Summary discussion exceeds the model budget",
        ),
        429: TEACHER_AI_RATE_LIMITED_RESPONSE,
        502: json_detail_example(
            "Provider output invalid.", "Summary discussion failed"
        ),
        503: json_detail_example(
            "Provider busy or unavailable.", "Summary discussion failed"
        ),
        504: json_detail_example(
            "Provider timed out.", "Summary discussion took too long and was stopped"
        ),
    },
)
async def discuss_summary(
    topicId: UUID,
    payload: SummaryDiscussionRequest,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SummaryDiscussionResponse:
    """Discuss the latest draft's grouping with the model. Nothing is saved.

    Send the whole conversation each time; the last message must come from
    the teacher. Older turns are dropped when the request is too large.
    """
    return await summary_discussion.discuss(
        db, teacher=teacher, topic_id=topicId, messages=payload.messages
    )


@router.get("/topics/{topicId}/summary")
async def read_summary(
    topicId: UUID,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    version: Annotated[int | None, Query(ge=1)] = None,
) -> TeacherSummaryResponse:
    """Return the instructor's summary draft and publish state."""
    return await summary_service.read_teacher_summary(
        db, teacher=teacher, topic_id=topicId, version=version
    )


@router.patch("/topics/{topicId}/summary")
async def edit_summary(
    topicId: UUID,
    payload: SummaryTextRequest,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SummaryDraftResponse:
    """Replace the overview and viewpoint text, and set the status back to draft."""
    return await summary_service.edit_summary(
        db,
        teacher=teacher,
        topic_id=topicId,
        overview=payload.overview,
        viewpoint_summary=payload.viewpoint_summary,
        edits=payload.section_edits(),
    )


@router.delete(
    "/topics/{topicId}/summary/draft",
    responses={
        403: {"description": "Teacher role and course instructor membership required."},
        404: {"description": "Topic not found."},
        409: json_detail_example(
            "Nothing is published to go back to, or a new draft is being generated.",
            "No published summary",
        ),
    },
)
async def discard_summary_draft(
    topicId: UUID,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TeacherSummaryResponse:
    """Delete the unpublished draft and go back to the published version."""
    return await summary_service.discard_draft(db, teacher=teacher, topic_id=topicId)


@router.post(
    "/topics/{topicId}/summary/review",
    response_model_exclude_unset=True,
)
async def review_summary(
    topicId: UUID,
    payload: SummaryTextRequest,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReviewSummaryResponse:
    """Store the visible text when it changed, then mark that version reviewed."""
    return await summary_service.review_summary(
        db,
        teacher=teacher,
        topic_id=topicId,
        overview=payload.overview,
        viewpoint_summary=payload.viewpoint_summary,
        edits=payload.section_edits(),
    )


@router.post(
    "/topics/{topicId}/summary/publish",
    response_model_exclude_unset=True,
    responses=SUMMARY_PUBLISH_RESPONSES,
)
async def publish_summary(
    topicId: UUID,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PublishSummaryResponse:
    """Publish the latest summary when that version is reviewed."""
    return await summary_service.publish_summary(db, teacher=teacher, topic_id=topicId)


@router.post(
    "/topics/{topicId}/summary/withdraw",
    response_model_exclude_unset=True,
)
async def withdraw_summary(
    topicId: UUID,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WithdrawSummaryResponse:
    """Withdraw the published class summary."""
    return await summary_service.withdraw_summary(db, teacher=teacher, topic_id=topicId)


@router.get("/topics/{topicId}/summary/published")
async def read_published_summary(
    topicId: UUID,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PublishedSummaryResponse:
    """Return the published summary for a member of the course."""
    return await summary_service.read_published(db, user=current_user, topic_id=topicId)


@router.get(
    "/topics/{topicId}/conversation-status", response_model=ConversationStatusResponse
)
async def read_conversation_status(
    topicId: UUID, teacher: TeacherUser, db: Annotated[AsyncSession, Depends(get_db)]
):
    """Query open-dialogue count before showing the teacher confirmation."""
    from app.services.conversation_closure import read_status

    return await read_status(db, teacher=teacher, topic_id=topicId)


@router.post(
    "/topics/{topicId}/end-conversation",
    response_model=ConversationStatusResponse,
    responses={
        400: {"description": "Activity still in setup."},
        403: {"description": "Teacher role and course instructor membership required."},
        404: {"description": "Topic not found."},
        409: {
            "description": "Confirmation required; detail contains code and current open_dialogue_count."
        },
    },
)
async def end_conversation(
    topicId: UUID,
    payload: EndConversationRequest,
    teacher: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Permanently end Stage2, queue personal reports, then automatically synthesize.

    confirm_open_dialogues=true authorizes closing currently open dialogues.
    Returns job status; use GET summary to poll the draft. No automatic publication.
    """
    from app.services.conversation_closure import close

    return await close(
        db, teacher=teacher, topic_id=topicId, confirm=payload.confirm_open_dialogues
    )
