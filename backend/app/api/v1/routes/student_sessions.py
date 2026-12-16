"""Dialogue history, reply, and end. Creating a session stays on the topic routes."""

import json
from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ActiveUser, get_db
from app.api.openapi_responses import (
    DIALOGUE_END_RESPONSES,
    DIALOGUE_READ_RESPONSES,
    DIALOGUE_STREAM_RESPONSES,
    LOOKUP_ASK_RESPONSES,
)
from app.crud import user as user_crud
from app.schemas.dialogue import (
    DialogueHistoryResponse,
    EndDialogueRequest,
    EndDialogueResponse,
    StreamDone,
    StreamDoneEvent,
    StreamMessageRequest,
)
from app.schemas.lookup import LookupHistoryResponse, LookupRequest, LookupResponse
from app.services import dialogue as dialogue_service
from app.services import lookup as lookup_service
from app.services.model_client import OpenAIChatClient

router = APIRouter(tags=["dialogue"])


def _sse(done: StreamDone) -> Iterator[str]:
    # SSE uses CR/LF framing, not Python's broader Unicode splitlines rules.
    # Keep trailing empty lines so the decoded text retains its final newline.
    lines = done.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line in lines:
        yield f"data: {line}\n"
    yield "\n"
    payload = json.dumps(
        StreamDoneEvent.model_validate(done.model_dump()).model_dump(mode="json")
    )
    yield f"event: done\ndata: {payload}\n\n"


@router.get(
    "/sessions/{sessionId}/messages",
    response_model=DialogueHistoryResponse,
    responses={
        **DIALOGUE_READ_RESPONSES,
        502: {"description": "Opening translation failed"},
        503: {"description": "Opening translation temporarily unavailable"},
    },
)
async def read_dialogue_messages(
    sessionId: UUID,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    original: Annotated[
        bool,
        Query(
            description=(
                "Skip the opening translation and return the teacher's original text. "
                "Fallback for students when the translation returns 502/503."
            )
        ),
    ] = False,
) -> DialogueHistoryResponse:
    """Return this student's messages for the dialogue."""
    return await dialogue_service.read_history(
        db,
        user_id=current_user.id,
        session_id=sessionId,
        language=None if original else user_crud.preferred_language_code(current_user),
    )


@router.post(
    "/sessions/{sessionId}/messages/stream",
    response_class=StreamingResponse,
    responses=DIALOGUE_STREAM_RESPONSES,
)
async def stream_dialogue_reply(
    sessionId: UUID,
    payload: StreamMessageRequest,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StreamingResponse:
    """Return one unnamed text event, then a named `done` JSON event.

    Inference and persistence finish before the SSE response starts; this is not
    token-by-token provider streaming. Failures before that point are JSON HTTP
    errors. Retry the same logical submission with the same request_id/content:
    a committed reply is replayed without another model call. A request_id is not
    a guarantee of exactly-once provider billing after an ambiguous failure.
    """
    done = await dialogue_service.send_reply(
        db,
        OpenAIChatClient(),
        user_id=current_user.id,
        session_id=sessionId,
        content=payload.content,
        request_id=payload.request_id,
        language=user_crud.preferred_language_code(current_user),
    )
    return StreamingResponse(_sse(done), media_type="text/event-stream")


@router.post(
    "/sessions/{sessionId}/end",
    response_model=EndDialogueResponse,
    responses=DIALOGUE_END_RESPONSES,
)
async def end_dialogue(
    sessionId: UUID,
    payload: EndDialogueRequest,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EndDialogueResponse:
    """Complete after goal achievement, finish after three answers, continue or abandon.

    Continue clears consent but retains goal achievement. Complete and finish
    atomically enqueue a report; GET report polls and POST report retries/reuses.
    The final allowed reply automatically ends with reason turn_limit.
    Abandoned and closed_by_summary dialogues are not report-eligible.
    """
    return await dialogue_service.end_dialogue(
        db,
        user_id=current_user.id,
        session_id=sessionId,
        action=payload.action,
    )


@router.get(
    "/sessions/{sessionId}/lookups",
    response_model=LookupHistoryResponse,
    responses=DIALOGUE_READ_RESPONSES,
)
async def read_lookups(
    sessionId: UUID,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LookupHistoryResponse:
    """Return this student's side lookup chat for the dialogue (#309)."""
    return await lookup_service.read_lookups(
        db, user_id=current_user.id, session_id=sessionId
    )


@router.post(
    "/sessions/{sessionId}/lookups",
    response_model=LookupResponse,
    responses=LOOKUP_ASK_RESPONSES,
)
async def ask_lookup(
    sessionId: UUID,
    payload: LookupRequest,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LookupResponse:
    """Ask about a term or content of the dialogue without using a turn.

    The answer explains; it does not answer the inquiry for the student.
    Lookups are stored apart from the dialogue and never enter reports.
    Retry with the same request_id to get the stored answer without a model call.
    """
    return await lookup_service.ask_lookup(
        db,
        OpenAIChatClient(),
        user_id=current_user.id,
        session_id=sessionId,
        content=payload.content,
        quote=payload.quote,
        request_id=payload.request_id,
        language=user_crud.preferred_language_code(current_user),
    )
