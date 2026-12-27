"""One Stage 2 student turn: validity gate, progress, then the visible reply.

A turn makes up to three model calls:

1. validity: off_topic, no_reason, or valid. Off-topic ends the turn with a
   localized explanation and makes no further turn calls.
2. no_reason: ask for a reason and return, without progress analysis.
3. valid: status analysis followed by the ordinary planning reply.

At the cap, on-topic answers still update progress, then use fixed closing copy
without a further question. Existing referenced reasons accompany the gate.

Readiness is decided by the server from the progress snapshot, not by the model.

When the caller passes ``on_reply_text``, the call that writes the visible reply
(planning or ask-for-reason) streams, and the reply's characters are passed on
as they arrive. Validity and status still finish before that call starts.
``on_progress`` hears which stage the turn has reached, so the student sees more
than a waiting indicator before the first character.
"""

from __future__ import annotations

import json
import time
import tomllib
from collections.abc import Awaitable, Callable
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

from app.core.config import settings
from app.core.enums import MessageSender
from app.core.prompts import PromptDefinition
from app.models.message import DialogueMessage
from app.models.topic import Topic
from app.services import ai_diagnostics
from app.services.dialogue_lifecycle import inquiry_ready
from app.services.dialogue_progress import (
    MAX_EVIDENCE_PER_UPDATE,
    MAX_SNAPSHOT_EVIDENCE,
    MILESTONES,
    defer_unordered_response,
    empty_progress,
    evidence_reference_issues,
    merge_progress,
    sample_progress_evidence,
    validate_progress,
)
from app.services.model_client import (
    STREAM_TOTAL_TIMEOUT_S,
    ModelCallError,
    ModelClient,
    ModelTimeoutError,
    limits_for,
    stream_refused,
)
from app.services.reply_stream import JsonFieldReader
from app.services.token_budget import (
    ContextWindowExceeded,
    estimate_total_request_tokens,
)

# Receives the visible reply text piece by piece while it is generated.
ReplyTextSink = Callable[[str], Awaitable[None]]
# What the student sees while waiting: reading the answer (validity and context),
# analysing progress (status), then writing the next question (the reply call).
ProgressStage = Literal["understanding", "analyzing", "planning"]
ProgressSink = Callable[[ProgressStage], Awaitable[None]]

_QUESTION_MARKS = ("?", "\uff1f")
_MESSAGES_PATH = Path(__file__).resolve().parents[1] / "core" / "dialogue_messages.toml"
_MESSAGES: dict[str, dict[str, str]] = tomllib.loads(
    _MESSAGES_PATH.read_text(encoding="utf-8")
)

MOVES = (
    "address_core_gap",
    "clarify_position",
    "elicit_reason",
    "present_counterexample",
    "change_one_condition",
    "invite_response",
    "consolidate",
)
# One 240-character core gap plus JSON fields; the pre-status context builder
# cannot yet know the gap found in this turn. Reserve its worst-case UTF-8 cost.
CORE_GUIDANCE_TOKEN_RESERVE = 1400
STATUSES = (
    "continue",
    "ready",
    "partial_complete",
    "student_requested_stop",
    "safety_interruption",
)
SAFETY_LEVELS = (
    "normal",
    "restricted_request",
    "safeguarding_concern",
    "urgent_risk",
)


class _Output(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
    )


class MilestoneOut(_Output):
    met: bool
    evidence_exchange: int | None = Field(default=None, ge=1, le=15)
    summary: str = Field(max_length=1000)


class EvidenceOut(_Output):
    text: str = Field(max_length=1000)
    evidence_exchanges: list[Annotated[int, Field(strict=True, ge=1, le=15)]] = Field(
        max_length=6
    )


class CoreAssessmentOut(_Output):
    model_config = ConfigDict(strict=True)
    addressed: bool
    position_exchange: int | None = Field(ge=1, le=15)
    challenge_exchange: int | None = Field(ge=1, le=15)
    response_exchange: int | None = Field(ge=1, le=15)
    summary: str = Field(max_length=500)
    gaps: list[Annotated[str, Field(min_length=1, max_length=240)]] = Field(
        max_length=3
    )
    # Server-stamped snapshot field; the provider does not supply it.
    assessed_exchange: int | None = Field(default=None, ge=1, le=15)
    status_ready: bool = False


SnapshotEvidence = Annotated[list[EvidenceOut], Field(max_length=MAX_SNAPSHOT_EVIDENCE)]
UpdateEvidence = Annotated[list[EvidenceOut], Field(max_length=MAX_EVIDENCE_PER_UPDATE)]


class ProgressOut(_Output):
    position: MilestoneOut
    reason: MilestoneOut
    examination: MilestoneOut
    response: MilestoneOut
    core_assessment: CoreAssessmentOut | None = None
    current_position: str = Field(max_length=1400)
    reasoned_uncertainty: str = Field(max_length=1400)
    definitions: SnapshotEvidence
    reasons: SnapshotEvidence
    assumptions: SnapshotEvidence
    alternatives: SnapshotEvidence
    counterexamples: SnapshotEvidence
    revisions_or_defences: SnapshotEvidence
    unresolved_questions: list[str] = Field(max_length=10)
    focal_tension_connection: str = Field(max_length=1400)
    dialogue_movement: str = Field(max_length=1400)
    stalled_turns: int = Field(ge=0, le=15)


class ProgressDelta(_Output):
    position: MilestoneOut | None
    reason: MilestoneOut | None
    examination: MilestoneOut | None
    response: MilestoneOut | None
    core_assessment: CoreAssessmentOut | None = None
    current_position: Annotated[str, Field(max_length=1400)] | None
    reasoned_uncertainty: Annotated[str, Field(max_length=1400)] | None
    definitions: UpdateEvidence | None
    reasons: UpdateEvidence | None
    assumptions: UpdateEvidence | None
    alternatives: UpdateEvidence | None
    counterexamples: UpdateEvidence | None
    revisions_or_defences: UpdateEvidence | None
    unresolved_questions: Annotated[list[str], Field(max_length=10)] | None
    focal_tension_connection: Annotated[str, Field(max_length=1400)] | None
    dialogue_movement: Annotated[str, Field(max_length=1400)] | None
    stalled_turns: Annotated[int, Field(ge=0, le=15)] | None


class StatusOut(_Output):
    progress: ProgressDelta
    status: Literal[
        "continue",
        "ready",
        "partial_complete",
        "student_requested_stop",
        "safety_interruption",
    ]
    safety_level: Literal[
        "normal",
        "restricted_request",
        "safeguarding_concern",
        "urgent_risk",
    ]


class ValidityOut(_Output):
    thinking_progress: str = Field(max_length=1000)
    validity: Literal["off_topic", "no_reason", "valid"]


class AskForReasonOut(_Output):
    hint: str = Field(min_length=1, max_length=1000)


class PlanningOut(_Output):
    method: Literal[
        "address_core_gap",
        "present_counterexample",
        "change_one_condition",
        "clarify_position",
        "elicit_reason",
        "invite_response",
        "consolidate",
    ]
    content: str = Field(min_length=1, max_length=1000)


def _obj(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(properties),
    }


_STRING = {"type": "string"}
_INTEGER = {"type": "integer"}
_BOOLEAN = {"type": "boolean"}


def _enum(values: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


_MILESTONE = _obj(
    {
        "met": _BOOLEAN,
        "evidenceExchange": {"type": ["integer", "null"]},
        "summary": _STRING,
    }
)
_EVIDENCE = _obj(
    {
        "text": _STRING,
        "evidenceExchanges": {"type": "array", "items": _INTEGER},
    }
)
_EVIDENCE_LIST = {"type": "array", "items": _EVIDENCE}
_CORE_ASSESSMENT = _obj(
    {
        "addressed": _BOOLEAN,
        "positionExchange": {"type": ["integer", "null"]},
        "challengeExchange": {"type": ["integer", "null"]},
        "responseExchange": {"type": ["integer", "null"]},
        "summary": _STRING,
        "gaps": {"type": "array", "items": _STRING},
    }
)
_PROGRESS = _obj(
    {
        "position": _MILESTONE,
        "reason": _MILESTONE,
        "examination": _MILESTONE,
        "response": _MILESTONE,
        "coreAssessment": _CORE_ASSESSMENT,
        "currentPosition": _STRING,
        "reasonedUncertainty": _STRING,
        "definitions": _EVIDENCE_LIST,
        "reasons": _EVIDENCE_LIST,
        "assumptions": _EVIDENCE_LIST,
        "alternatives": _EVIDENCE_LIST,
        "counterexamples": _EVIDENCE_LIST,
        "revisionsOrDefences": _EVIDENCE_LIST,
        "unresolvedQuestions": {"type": "array", "items": _STRING},
        "focalTensionConnection": _STRING,
        "dialogueMovement": _STRING,
        "stalledTurns": _INTEGER,
    }
)
VALIDITY_SCHEMA = _obj(
    {
        "thinkingProgress": _STRING,
        "validity": _enum(("off_topic", "no_reason", "valid")),
    }
)
ASK_FOR_REASON_SCHEMA = _obj({"hint": _STRING})
STATUS_SCHEMA = _obj(
    {
        "progress": _obj(
            {
                key: {"anyOf": [schema, {"type": "null"}]}
                for key, schema in _PROGRESS["properties"].items()
            }
        ),
        "status": _enum(STATUSES),
        "safetyLevel": _enum(SAFETY_LEVELS),
    }
)
PLANNING_SCHEMA = _obj(
    {
        "method": _enum(MOVES),
        "content": _STRING,
    }
)


@dataclass(frozen=True)
class TurnPrompts:
    validity: PromptDefinition
    status: PromptDefinition
    dialogue: PromptDefinition
    ask_for_reason: PromptDefinition


@dataclass(frozen=True)
class TurnResult:
    reply: str
    move: str
    status: str
    safety_level: str
    progress: dict[str, Any]
    goal_reached: bool
    prompt_versions: dict[str, str]


def unrelated_reply(language: str, reason: str = "") -> str:
    table = _MESSAGES["unrelated_response"]
    reply = table.get(language, table["zh-TW"])
    # The model supplies only a student-facing explanation, not a reasoning trace.
    reason = " ".join(reason.split())[:240]
    if not reason:
        return reply
    labels = _MESSAGES["unrelated_response_reason"]
    return f"{reply}\n{labels.get(language, labels['zh-TW'])}{reason}"


def turn_limit_reply(language: str) -> str:
    table = _MESSAGES["turn_limit_reply"]
    return table.get(language, table["zh-TW"])


def established_thinking(progress: dict[str, Any], before_exchange: int) -> dict:
    """Bounded, already referenced reasoning for the validity/reason gate."""
    reasons = []
    for row in reversed(progress.get("reasons") or []):
        refs = row.get("evidenceExchanges") or []
        if refs and all(
            type(ref) is int and 1 <= ref < before_exchange for ref in refs
        ):
            reasons.append({"text": row["text"][:200], "evidenceExchanges": refs})
        if len(reasons) == 2:
            break
    return {
        "currentPosition": (progress.get("currentPosition") or "")[:240],
        "reasons": list(reversed(reasons)),
    }


def _move_of(message: DialogueMessage) -> str | None:
    meta = message.generation_meta or {}
    move = (meta.get("analysis") or {}).get("move")
    if move == "ask_for_reason" and meta.get("prompt_stage") == "dialogue":
        return None
    return move


def question_before(messages: list[DialogueMessage], fallback: str) -> str:
    """The latest tutor message that asked something, or the inquiry question."""
    for message in reversed(messages):
        if message.sender != MessageSender.AI:
            continue
        if _move_of(message) in {"ask_for_reason", "unrelated_response"}:
            continue
        if _move_of(message) == "consolidate" or any(
            mark in message.content for mark in _QUESTION_MARKS
        ):
            return message.content
    return fallback


class ReasonAnswer(TypedDict):
    exchange: int
    answer: str


def previous_reason_answers(messages: list[DialogueMessage]) -> list[ReasonAnswer]:
    """Collect relevant answers waiting for reasons to the same tutor question.

    The stored move identifies a clarification; question punctuation alone cannot
    distinguish a new inquiry from a request to explain a previous answer.
    """
    answers: list[ReasonAnswer] = []
    pending: ReasonAnswer | None = None
    exchange = 0
    for message in messages:
        if message.sender == MessageSender.STUDENT:
            exchange += 1
            pending = {"exchange": exchange, "answer": message.content}
            continue
        move = _move_of(message)
        if move == "ask_for_reason" and pending is not None:
            answers.append(pending)
        elif move != "unrelated_response":
            answers.clear()
        pending = None
    return answers


def brief_of(topic: Topic) -> dict[str, Any]:
    return {
        "learnerBand": topic.age_band,
        "targetExchanges": topic.max_turns,
        "theme": topic.inquiry_topic,
        "inquiryQuestion": topic.core_question,
        "inquiryFocus": topic.inquiry_focus or "",
        "necessaryContext": topic.background_info or "",
        "exclusions": topic.exclusions or "",
        "openingMessage": topic.opening_message or "",
    }


def dialogue_language(topic: Topic, language: str | None = None) -> str:
    """The language the tutor replies in.

    The student's own preferred language wins; without one, fall back to the
    activity's content language and then the configured default.
    """
    return language or topic.content_language or settings.DEFAULT_LANGUAGE_CODE


def planning_material(
    topic: Topic,
    transcript: str,
    language: str | None = None,
    *,
    progress: dict[str, Any] | None = None,
    exchange: int = 0,
) -> str:
    progress = progress or empty_progress()
    milestones = {
        name: {key: progress[name][key] for key in ("met", "evidenceExchange")}
        for name in MILESTONES
    }
    missing = [name for name in MILESTONES if not milestones[name]["met"]]
    core = progress.get("coreAssessment") or {}
    current_core = core.get("assessedExchange") == exchange
    core_gaps = core.get("gaps", []) if current_core else []
    core_pending = not missing and not inquiry_ready(progress, exchange)
    remaining = None if topic.max_turns is None else max(0, topic.max_turns - exchange)
    return json.dumps(
        {
            "approvedInquiryBrief": brief_of(topic),
            "interfaceLanguage": dialogue_language(topic, language),
            "dialogueRecord": transcript,
            "currentProgress": milestones,
            "coreQuestionGuidance": {
                "assessedThisTurn": current_core,
                "canEnd": inquiry_ready(progress, exchange),
                # Focus one gap per question; retain the full list in progress.
                "priorityGap": core_gaps[0] if core_pending and core_gaps else None,
                "blockingGapCount": len(core_gaps),
            },
            "milestoneGuidance": {
                "currentExchange": exchange,
                "remainingStudentTurns": remaining,
                "unmetMilestones": missing,
                "priorityMilestone": "core_question"
                if core_pending
                else missing[0]
                if missing
                else None,
                "action": "close_at_turn_limit"
                if remaining == 0
                else "address_core_gap"
                if core_pending
                else "focus_missing_milestone"
                if missing
                else "consolidate",
            },
        },
        ensure_ascii=False,
    )


def _check_budget(kwargs: dict[str, Any]) -> None:
    estimate = estimate_total_request_tokens(
        model_id=kwargs["model"],
        instructions=kwargs["instructions"],
        material=kwargs["material"],
        schema=kwargs["schema"],
        output_tokens=kwargs["max_tokens"],
    )
    if estimate > settings.DIALOGUE_CONTEXT_TOKEN_BUDGET:
        raise ContextWindowExceeded(
            f"{kwargs['name']} exceeds the dialogue context budget"
        )


async def _bounded_object(client: ModelClient, **kwargs) -> dict:
    _check_budget(kwargs)
    return await client.complete_object(**kwargs)


async def _status_object(
    client: ModelClient,
    *,
    prompt: PromptDefinition,
    material: str,
    model_id: str,
    api_key: str | None,
) -> dict:
    name = "dialogue_status"
    request = {
        "name": name,
        "schema": STATUS_SCHEMA,
        "instructions": prompt.instructions,
        "material": material,
        "model": model_id,
        "api_key": api_key,
    }
    try:
        return await _bounded_object(
            client, max_tokens=prompt.max_output_tokens, **request
        )
    except ModelCallError as exc:
        ceiling = limits_for(name).max_tokens
        if exc.reason != "output_truncated" or ceiling <= prompt.max_output_tokens:
            raise
        ai_diagnostics.emit(
            "status_truncation_retry",
            initial_max_output_tokens=prompt.max_output_tokens,
            retry_max_output_tokens=ceiling,
        )
        try:
            return await _bounded_object(client, max_tokens=ceiling, **request)
        except ContextWindowExceeded:
            ai_diagnostics.emit(
                "status_truncation_retry_blocked", reason="context_budget"
            )
            raise exc from None


async def _bounded_reply(
    client: ModelClient,
    *,
    field: str,
    on_reply_text: ReplyTextSink | None,
    **kwargs,
) -> dict:
    """The call that writes the visible reply; ``field`` holds the reply text.

    With ``on_reply_text`` and a client that can stream, the text of ``field`` is
    passed on while the model writes it. Otherwise this is ``_bounded_object``.
    The returned object is validated by the caller exactly as before.

    If the provider does not accept streaming (HTTP 400 or a plain JSON body, see
    ``stream_refused``) and no text was passed on yet, the call is made once more
    without streaming. Any other failure is raised as it is. Both calls share
    ``STREAM_TOTAL_TIMEOUT_S``: nothing is sent to the student in between, and
    the browser gives up after 150 s of silence. Each attempt writes its own AI
    usage record.
    """
    stream_object = getattr(client, "stream_object", None)
    if on_reply_text is None or stream_object is None:
        return await _bounded_object(client, **kwargs)
    _check_budget(kwargs)
    reader = JsonFieldReader(field)
    text_sent = False
    deadline = time.monotonic() + STREAM_TOTAL_TIMEOUT_S

    async def forward(raw: str) -> None:
        nonlocal text_sent
        text = reader.feed(raw)
        if text:
            text_sent = True
            await on_reply_text(text)

    try:
        return await stream_object(on_content=forward, **kwargs)
    except ModelCallError as exc:
        if text_sent or not stream_refused(exc):
            raise
    remaining_s = deadline - time.monotonic()
    if remaining_s <= 0:
        raise ModelTimeoutError()
    ai_diagnostics.emit("stream_fallback")
    return await _bounded_object(client, timeout_s=remaining_s, **kwargs)


async def _report(on_progress: ProgressSink | None, stage: ProgressStage) -> None:
    if on_progress is not None:
        await on_progress(stage)


def _parse[T: BaseModel](model: type[T], raw: dict[str, Any]) -> T:
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        ai_diagnostics.validation_failure(model.__name__, exc)
        raise ModelCallError(200, reason="schema_validation") from None


def _apply_status_delta(
    status: StatusOut, previous: dict[str, Any], exchange: int
) -> dict[str, Any]:
    changes = status.progress.model_dump(by_alias=True)
    issues = evidence_reference_issues(changes, exchange)
    if issues:
        ai_diagnostics.emit(
            "evidence_validation_failed", issues=issues, exchange=exchange
        )
        raise ModelCallError(200, reason="invalid_progress_evidence")
    progress = merge_progress(previous, changes)
    assessment = changes.get("coreAssessment")
    # Unlike cumulative milestones, core readiness must be reconsidered each
    # valid turn. Null cannot carry yesterday's permission forward.
    progress["coreAssessment"] = (
        {
            **assessment,
            "assessedExchange": exchange,
            "statusReady": status.status == "ready",
        }
        if assessment is not None
        else None
    )
    return progress


async def run_turn(
    client: ModelClient,
    *,
    prompts: TurnPrompts,
    topic: Topic,
    question: str,
    latest: str,
    transcript_material: str,
    previous_progress: dict[str, Any] | None,
    exchange: int,
    model_id: str,
    validity_model: str,
    api_key: str | None = None,
    previous_answers: list[ReasonAnswer] | None = None,
    language: str | None = None,
    on_reply_text: ReplyTextSink | None = None,
    on_progress: ProgressSink | None = None,
) -> TurnResult:
    """Run validity, status, and the appropriate reply task.

    ``language`` is the student's preferred language; None uses the topic's.
    ``on_reply_text`` receives the reply as it streams. It is not called for an
    off-topic answer or at the turn cap, whose fixed text is only in the result.
    ``on_progress`` hears ``analyzing`` before the status call and ``planning``
    before the reply call; the caller reports ``understanding`` itself, since
    work before this function (context building) belongs to that stage.
    """
    language = dialogue_language(topic, language)
    base_progress = previous_progress or empty_progress()
    at_cap = topic.max_turns is not None and exchange >= topic.max_turns
    answer_material = {
        "interfaceLanguage": language,
        "question": question,
        "previousAnswers": previous_answers or [],
        "answer": latest,
        "establishedThinking": established_thinking(base_progress, exchange),
    }
    validity_raw = await _bounded_object(
        client,
        name="dialogue_validity",
        schema=VALIDITY_SCHEMA,
        instructions=prompts.validity.instructions,
        material=json.dumps(answer_material, ensure_ascii=False),
        model=validity_model,
        max_tokens=prompts.validity.max_output_tokens,
        api_key=api_key,
    )
    validity = _parse(ValidityOut, validity_raw)
    ai_diagnostics.emit(
        "validity_decision", validity=validity.validity, exchange=exchange
    )
    if validity.validity == "off_topic":
        return TurnResult(
            reply=turn_limit_reply(language)
            if at_cap
            else unrelated_reply(language, validity.thinking_progress),
            move="consolidate" if at_cap else "unrelated_response",
            status="continue",
            safety_level="normal",
            progress=deepcopy(base_progress),
            goal_reached=False,
            prompt_versions={"validity": prompts.validity.version},
        )

    if validity.validity == "no_reason" and not at_cap:
        await _report(on_progress, "planning")
        hint_raw = await _bounded_reply(
            client,
            field="hint",
            on_reply_text=on_reply_text,
            name="dialogue_ask_for_reason",
            schema=ASK_FOR_REASON_SCHEMA,
            instructions=prompts.ask_for_reason.instructions,
            material=json.dumps(
                {**answer_material, "learnerBand": topic.age_band}, ensure_ascii=False
            ),
            model=model_id,
            max_tokens=prompts.ask_for_reason.max_output_tokens,
            api_key=api_key,
        )
        hint = _parse(AskForReasonOut, hint_raw).hint.strip()
        if not hint:
            raise ModelCallError(200, reason="schema_validation")
        return TurnResult(
            reply=hint,
            move="ask_for_reason",
            status="continue",
            safety_level="normal",
            progress=deepcopy(base_progress),
            goal_reached=False,
            prompt_versions={
                "validity": prompts.validity.version,
                "ask_for_reason": prompts.ask_for_reason.version,
            },
        )

    await _report(on_progress, "analyzing")
    status_raw = await _status_object(
        client,
        prompt=prompts.status,
        material=json.dumps(
            {
                "approvedInquiryBrief": brief_of(topic),
                "interfaceLanguage": language,
                "previousProgress": sample_progress_evidence(base_progress),
                "currentExchange": exchange,
                "question": question,
                "previousAnswers": previous_answers or [],
                "answer": latest,
            },
            ensure_ascii=False,
        ),
        model_id=model_id,
        api_key=api_key,
    )
    status = _parse(StatusOut, status_raw)
    proposed_progress = _apply_status_delta(status, base_progress, exchange)
    progress = defer_unordered_response(proposed_progress, exchange)
    if progress is not proposed_progress:
        ai_diagnostics.emit("response_milestone_deferred", exchange=exchange)
    check = validate_progress(progress, exchange)
    if check.issues:
        ai_diagnostics.emit(
            "evidence_validation_failed", issues=check.issues, exchange=exchange
        )
        raise ModelCallError(200, reason="invalid_progress_evidence")

    if at_cap:
        # Accept the last answer into analysis, but never ask an unanswerable
        # follow-up after the server is about to close the session.
        return TurnResult(
            reply=turn_limit_reply(language),
            move="consolidate",
            status=status.status if inquiry_ready(progress, exchange) else "continue",
            safety_level=status.safety_level,
            progress=progress,
            goal_reached=inquiry_ready(progress, exchange) and status.status == "ready",
            prompt_versions={
                "validity": prompts.validity.version,
                "status": prompts.status.version,
            },
        )

    material = planning_material(
        topic, transcript_material, language, progress=progress, exchange=exchange
    )
    must_address_core = (
        json.loads(material)["milestoneGuidance"]["action"] == "address_core_gap"
    )
    planning_schema = (
        _obj(
            {
                "method": _enum(("address_core_gap",)),
                "content": _STRING,
            }
        )
        if must_address_core
        else PLANNING_SCHEMA
    )
    await _report(on_progress, "planning")
    planning_raw = await _bounded_reply(
        client,
        field="content",
        on_reply_text=on_reply_text,
        name="dialogue_planning",
        schema=planning_schema,
        instructions=prompts.dialogue.instructions,
        material=material,
        model=model_id,
        max_tokens=prompts.dialogue.max_output_tokens,
        api_key=api_key,
    )
    planning = _parse(PlanningOut, planning_raw)
    if must_address_core and planning.method != "address_core_gap":
        raise ModelCallError(200, reason="invalid_core_guidance")

    check = validate_progress(progress, exchange)
    return TurnResult(
        reply=planning.content,
        move=planning.method,
        status="continue"
        if not inquiry_ready(progress, exchange) and status.status == "ready"
        else status.status,
        safety_level=status.safety_level,
        progress=progress,
        goal_reached=inquiry_ready(progress, exchange) and status.status == "ready",
        prompt_versions={
            "validity": prompts.validity.version,
            "status": prompts.status.version,
            "dialogue": prompts.dialogue.version,
        },
    )


def dialogue_record(messages: list[DialogueMessage]) -> str:
    """The whole dialogue so far, with student exchange numbers."""
    lines: list[str] = []
    exchange = 0
    for message in messages:
        if message.sender == MessageSender.STUDENT:
            exchange += 1
            lines.append(f"exchange {exchange} student: {message.content}")
        else:
            lines.append(f"tutor: {message.content}")
    return "\n".join(lines)


async def catch_up_progress(
    client: ModelClient,
    *,
    prompt: PromptDefinition,
    topic: Topic,
    messages: list[DialogueMessage],
    model_id: str,
    api_key: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Build the starting progress for a session that began before progress existed.

    Status analysis covers the whole dialogue record. It runs once per such session,
    on its first turn after this change, so older dialogues can become ready on
    the same terms as new ones.
    """
    language = dialogue_language(topic, language)
    ai_diagnostics.emit(
        "progress_catch_up_started",
        task="dialogue_status",
        call_id=None,
        model=model_id,
        completed_turns=sum(m.sender == MessageSender.STUDENT for m in messages),
    )
    raw = await _status_object(
        client,
        prompt=prompt,
        material=json.dumps(
            {
                "approvedInquiryBrief": brief_of(topic),
                "interfaceLanguage": language,
                "previousProgress": empty_progress(),
                "dialogueRecord": dialogue_record(messages),
            },
            ensure_ascii=False,
        ),
        model_id=model_id,
        api_key=api_key,
    )
    exchanges = sum(message.sender == MessageSender.STUDENT for message in messages)
    proposed_progress = _apply_status_delta(
        _parse(StatusOut, raw), empty_progress(), exchanges
    )
    progress = defer_unordered_response(proposed_progress, exchanges)
    if progress is not proposed_progress:
        ai_diagnostics.emit(
            "response_milestone_deferred", exchange=exchanges, phase="legacy_catch_up"
        )
    if validate_progress(progress, exchanges).issues:
        ai_diagnostics.emit(
            "evidence_validation_failed", exchange=exchanges, phase="legacy_catch_up"
        )
        raise ModelCallError(200, reason="invalid_progress_evidence")
    return progress
