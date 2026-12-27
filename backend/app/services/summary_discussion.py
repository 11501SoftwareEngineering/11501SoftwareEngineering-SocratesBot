"""Teacher discussion about how the class summary is grouped. Nothing is saved.

The teacher talks the grouping over with the model first. A reply can carry a
``regroup_instruction``; the teacher sends it to POST /summary as ``guidance``
to regroup in the background (``summaries.start_summary``).
"""

from __future__ import annotations

import json
import re
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.enums import TopicStage
from app.core.prompts import PromptDefinition, PromptStage, prompt_for
from app.crud import summary as summary_crud
from app.models.user import User
from app.schemas.summary import (
    DISCUSSION_REPLY_LIMIT,
    GUIDANCE_LIMIT,
    SummaryDiscussionMessage,
)
from app.services import summaries
from app.services.central_synthesis import (
    MAX_PAYLOAD_BYTES,
    CentralReport,
    model_material,
    previous_groups,
    validate_reports,
)
from app.services.model_client import (
    ModelCallError,
    ModelTimeoutError,
    OpenAIChatClient,
)
from app.services.teacher_ai_settings import (
    CREDITS_EXHAUSTED_DETAIL,
    course_api_key,
    uses_own_key,
)
from app.services.token_budget import (
    UnsupportedModelTokenizerError,
    estimate_total_request_tokens,
)

client = OpenAIChatClient()

DISCUSSION_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "reply": {"type": "string"},
        "regroup_instruction": {"type": "string"},
    },
    "required": ["reply", "regroup_instruction"],
}

_REPORT_LABEL = re.compile(r"\breport_\d+\b")
# The panel shows plain text; Markdown emphasis would show as raw asterisks.
_MARKDOWN_EMPHASIS = re.compile(r"\*\*|__")


async def discuss(
    db: AsyncSession,
    *,
    teacher: User,
    topic_id: UUID,
    messages: list[SummaryDiscussionMessage],
) -> dict:
    """Answer the teacher's latest turn about the latest summary draft.

    Raises:
        HTTPException: 404 if the topic or summary is missing; 403 if the
            caller does not instruct the course; 400 before the summary
            stage; 409 if the reports no longer match; 413 if the request is
            too large; 502, 503 or 504 if the model call fails.
    """
    topic = await summaries._instructor_topic(db, teacher, topic_id)
    if topic.stage != TopicStage.SUMMARY.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Class summary is not ready for discussion",
        )
    latest = await summary_crud.latest_summary(db, topic.id)
    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found"
        )
    request = await summaries.native_request(db, topic)
    reports = validate_reports(request["reports"])
    model_id = request["model_id"]
    language = request["content_language"]
    version = latest.version
    body = dict(latest.body)
    api_key = await course_api_key(db, topic.course_id, topic_id=topic.id)
    # Release the transaction before the slow model call.
    await db.commit()

    prompt = prompt_for(PromptStage.SUMMARY_DISCUSSION)
    material = _fitting_material(
        prompt, model_id, reports, language, body, list(messages)
    )
    try:
        raw = await client.complete_object(
            name="summary_discussion",
            schema=DISCUSSION_SCHEMA,
            instructions=prompt.instructions,
            material=material,
            model=model_id,
            max_tokens=prompt.max_output_tokens,
            api_key=api_key,
        )
    except ModelCallError as exc:
        raise _model_failure(exc, own_key=uses_own_key(api_key, teacher.id)) from None
    reply, instruction = _validated(raw, language)
    return {
        "version": version,
        "reply": reply,
        "regroup_instruction": instruction,
    }


def discussion_material(
    reports: list[CentralReport],
    language: str,
    body: dict,
    messages: list[SummaryDiscussionMessage],
) -> dict:
    """Reports and the current grouping use the same temporary reportIds."""
    return {
        **model_material(reports, language),
        "currentSummary": {
            "overview": str(body.get("overview") or ""),
            "groups": previous_groups(body.get("groups") or [], reports),
        },
        "conversation": _conversation(messages),
    }


def _conversation(messages: list[SummaryDiscussionMessage]) -> list[dict]:
    """Keep the latest assistant reply whole; shorten older ones to save tokens."""
    latest_reply = max(
        (i for i, message in enumerate(messages) if message.role == "assistant"),
        default=-1,
    )
    turns = []
    for i, message in enumerate(messages):
        content = message.content
        if (
            message.role == "assistant"
            and i != latest_reply
            and len(content) > GUIDANCE_LIMIT
        ):
            content = content[:GUIDANCE_LIMIT].rstrip() + "…"
        turns.append({"role": message.role, "content": content})
    return turns


def _fitting_material(
    prompt: PromptDefinition,
    model_id: str,
    reports: list[CentralReport],
    language: str,
    body: dict,
    messages: list[SummaryDiscussionMessage],
) -> str:
    """Drop the oldest turns until the request fits; the last turn always stays."""
    kept = messages
    while True:
        encoded = json.dumps(
            discussion_material(reports, language, body, kept), ensure_ascii=False
        )
        try:
            fits = len(encoded.encode("utf-8")) <= MAX_PAYLOAD_BYTES and (
                estimate_total_request_tokens(
                    model_id=model_id,
                    instructions=prompt.instructions,
                    material=encoded,
                    schema=DISCUSSION_SCHEMA,
                    output_tokens=prompt.max_output_tokens,
                )
                <= settings.REPORT_CONTEXT_TOKEN_BUDGET
            )
        except UnsupportedModelTokenizerError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Configured model tokenizer is not supported",
            ) from None
        if fits:
            return encoded
        if len(kept) <= 1:
            raise HTTPException(
                status_code=413,
                detail="Summary discussion exceeds the model budget",
            )
        kept = kept[1:]


def _validated(raw: dict, language: str) -> tuple[str, str | None]:
    reply = raw.get("reply") if isinstance(raw, dict) else None
    instruction = raw.get("regroup_instruction") if isinstance(raw, dict) else None
    if not isinstance(reply, str):
        reply = ""
    if not isinstance(instruction, str):
        instruction = ""
    # Temporary reportIds mean nothing to the teacher.
    student = "a student" if language == "en" else "某位學生"
    reply = _MARKDOWN_EMPHASIS.sub("", _REPORT_LABEL.sub(student, reply)).strip()
    # The panel sends this reply back as an assistant turn, so it must pass
    # SummaryDiscussionMessage: not blank and within DISCUSSION_REPLY_LIMIT.
    reply = reply[:DISCUSSION_REPLY_LIMIT].rstrip()
    if not reply:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Summary discussion failed",
        )
    instruction = _MARKDOWN_EMPHASIS.sub("", _REPORT_LABEL.sub(student, instruction))
    instruction = instruction.strip()[:GUIDANCE_LIMIT]
    return reply, instruction or None


def _model_failure(exc: ModelCallError, *, own_key: bool = False) -> HTTPException:
    if isinstance(exc, ModelTimeoutError):
        return HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Summary discussion took too long and was stopped",
        )
    if own_key and exc.status_code == 402:
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=CREDITS_EXHAUSTED_DETAIL,
        )
    code = (
        status.HTTP_503_SERVICE_UNAVAILABLE
        if exc.status_code in {429, 503}
        else status.HTTP_502_BAD_GATEWAY
    )
    return HTTPException(status_code=code, detail="Summary discussion failed")
