"""Student side lookup chat (#309).

While answering the tutor, a student can ask about a term, a concept or a
sentence in the dialogue. The answer helps the student understand; it never
answers the inquiry for them. Lookups are stored apart from the dialogue, so
they do not count as turns, do not change progress and do not enter reports.
Each question is answered on its own: earlier lookups are kept for the
student to read but never sent to the model, so they cost no tokens.
"""

import json
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.enums import DialogueOutcome, MessageSender
from app.core.prompts import PromptStage, prompt_for
from app.crud import lookup as lookup_crud
from app.models.lookup_message import LookupMessage
from app.models.message import DialogueMessage
from app.models.session import Session
from app.models.topic import Topic
from app.schemas.lookup import (
    LookupHistoryResponse,
    LookupMessageItem,
    LookupResponse,
)
from app.services.dialogue import _model_http, _owned
from app.services.dialogue_turn import dialogue_language
from app.services.model_client import LOOKUP_TASK_NAME, ModelCallError, ModelClient
from app.services.teacher_ai_settings import course_api_key

# Every lookup is billed to the course owner's key, so each dialogue gets a cap.
MAX_LOOKUPS_PER_SESSION = 30
# Only the latest part of a long dialogue goes to the model.
RECORD_CHAR_LIMIT = 8000
ANSWER_CHAR_LIMIT = 4000

ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}

# Guards one backend process only, like dialogue._BUSY; several workers would need a DB lease.
_BUSY: set[UUID] = set()


def can_ask(topic: Topic, session: Session) -> bool:
    """Lookups help while answering, so only an open dialogue accepts them."""
    return (
        topic.stage == "conversation" and session.outcome == DialogueOutcome.OPEN.value
    )


def _item(message: LookupMessage) -> LookupMessageItem:
    return LookupMessageItem(
        message_id=message.id,
        sender=message.sender,
        content=message.content,
        quote=message.quote,
        created_at=message.created_at,
    )


def _asked(lookups: list[LookupMessage]) -> int:
    return sum(message.sender == MessageSender.STUDENT for message in lookups)


def _remaining(asked: int) -> int:
    return max(0, MAX_LOOKUPS_PER_SESSION - asked)


def saved_pair(
    lookups: list[LookupMessage], request_id: UUID
) -> tuple[LookupMessage, LookupMessage] | None:
    """The stored question with this request_id and the answer right after it."""
    for index, message in enumerate(lookups):
        if message.request_id != request_id:
            continue
        following = lookups[index + 1] if index + 1 < len(lookups) else None
        if following is not None and following.sender == MessageSender.AI:
            return message, following
        return None
    return None


def bounded_record(
    topic: Topic, messages: list[DialogueMessage], limit: int = RECORD_CHAR_LIMIT
) -> str:
    """The dialogue as tutor/student lines, dropping the oldest lines past ``limit``."""
    lines: list[str] = []
    opening = (topic.opening_message or "").strip()
    if opening and not (
        messages
        and messages[0].sender == MessageSender.AI
        and messages[0].content.strip() == opening
    ):
        lines.append(f"tutor: {opening}")
    for message in messages:
        speaker = "student" if message.sender == MessageSender.STUDENT else "tutor"
        lines.append(f"{speaker}: {message.content}")
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        if kept and used + len(line) + 1 > limit:
            kept.append("…")
            break
        kept.append(line[-limit:])
        used += len(line) + 1
    return "\n".join(reversed(kept))


def lookup_material(
    topic: Topic,
    *,
    record: str,
    question: str,
    quote: str | None,
    language: str | None,
) -> str:
    return json.dumps(
        {
            "approvedInquiryBrief": {
                "learnerBand": topic.age_band,
                "theme": topic.inquiry_topic,
                "inquiryQuestion": topic.core_question,
                "necessaryContext": topic.background_info or "",
                "exclusions": topic.exclusions or "",
            },
            "interfaceLanguage": dialogue_language(topic, language),
            "dialogueRecord": record,
            "highlightedText": quote or "",
            "studentQuestion": question,
        },
        ensure_ascii=False,
    )


async def read_lookups(
    db: AsyncSession, *, user_id: UUID, session_id: UUID
) -> LookupHistoryResponse:
    """Return this student's lookup chat for one dialogue.

    Raises:
        HTTPException: 404 if the session is missing or belongs to someone else.
    """
    session, topic, _messages = await _owned(db, user_id=user_id, session_id=session_id)
    lookups = await lookup_crud.list_lookups(db, session_id)
    remaining = _remaining(_asked(lookups))
    return LookupHistoryResponse(
        messages=[_item(message) for message in lookups],
        remaining=remaining,
        can_ask=can_ask(topic, session) and remaining > 0,
    )


async def ask_lookup(
    db: AsyncSession,
    client: ModelClient,
    *,
    user_id: UUID,
    session_id: UUID,
    content: str,
    quote: str | None,
    request_id: UUID,
    language: str | None = None,
) -> LookupResponse:
    """Answer one lookup question and store both messages.

    A retry with the same ``request_id`` returns the stored answer without a
    model call.

    Raises:
        HTTPException: 404 if the session is missing; 400 if the dialogue no
            longer accepts lookups or the limit is spent; 409 if another lookup
            is in progress; 502 or 503 if the model call fails.
    """
    session, topic, messages = await _owned(db, user_id=user_id, session_id=session_id)
    lookups = await lookup_crud.list_lookups(db, session_id)
    asked = _asked(lookups)
    saved = saved_pair(lookups, request_id)
    if saved is not None:
        return LookupResponse(
            question=_item(saved[0]),
            answer=_item(saved[1]),
            remaining=_remaining(asked),
        )
    if not can_ask(topic, session):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dialogue is not accepting lookups",
        )
    if asked >= MAX_LOOKUPS_PER_SESSION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Lookup limit reached"
        )
    api_key = await course_api_key(
        db, topic.course_id, topic_id=topic.id, session_id=session_id
    )
    prompt = prompt_for(PromptStage.DIALOGUE_LOOKUP)
    model_id = topic.model_id or settings.OPENAI_MODEL
    material = lookup_material(
        topic,
        record=bounded_record(topic, messages),
        question=content,
        quote=quote,
        language=language,
    )
    # Check and claim with no await in between, or two requests both pass.
    if session_id in _BUSY:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another lookup is in progress",
        )
    _BUSY.add(session_id)
    try:
        # Close the read transaction before the provider call.
        await db.commit()
        try:
            raw = await client.complete_object(
                name=LOOKUP_TASK_NAME,
                schema=ANSWER_SCHEMA,
                instructions=prompt.instructions,
                material=material,
                model=model_id,
                api_key=api_key,
                max_tokens=prompt.max_output_tokens,
            )
        except ModelCallError as exc:
            raise _model_http(exc) from exc
        answer = raw.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY, detail="Model call failed"
            )
        try:
            question_row, answer_row = await lookup_crud.save_lookup(
                db,
                session_id=session_id,
                question=content,
                quote=quote,
                request_id=request_id,
                answer=answer.strip()[:ANSWER_CHAR_LIMIT],
                prompt_stage=prompt.stage.value,
                prompt_version=prompt.version,
                model_id=model_id,
            )
            await db.commit()
        except IntegrityError:
            # Another worker stored the same request_id first: replay its answer.
            await db.rollback()
            replay = saved_pair(
                await lookup_crud.list_lookups(db, session_id), request_id
            )
            if replay is None:
                # The dialogue itself may be gone (course or student removed while
                # the model answered): that is a 404, not a conflict.
                await _owned(db, user_id=user_id, session_id=session_id)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Another lookup is in progress",
                ) from None
            question_row, answer_row = replay
        except Exception:
            await db.rollback()
            raise
    finally:
        _BUSY.discard(session_id)
    return LookupResponse(
        question=_item(question_row),
        answer=_item(answer_row),
        remaining=_remaining(asked + 1),
    )
