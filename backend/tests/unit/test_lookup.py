"""Student side lookup chat (#309): context, guards, replay and storage."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.prompts import PromptStage, prompt_for
from app.crud import lookup as lookup_crud
from app.crud import message as message_crud
from app.models.lookup_message import LookupMessage
from app.models.message import DialogueMessage
from app.models.session import Session
from app.models.topic import Topic
from app.schemas.lookup import LookupRequest
from app.services import ai_usage, lookup
from app.services.model_client import LOOKUP_TASK_NAME, ModelCallError, limits_for

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def _free_lookups():
    lookup._BUSY.clear()
    yield
    lookup._BUSY.clear()


_T0 = datetime(2026, 12, 8, tzinfo=UTC)


def _topic(**values) -> Topic:
    return Topic(
        id=uuid4(),
        course_id=uuid4(),
        created_by=uuid4(),
        title="Trolley",
        stage=values.pop("stage", "conversation"),
        max_turns=10,
        age_band="16-18",
        inquiry_topic="Ethics",
        core_question="Should you pull the lever?",
        inquiry_focus="SECRET-FOCUS",
        background_info="A runaway trolley.",
        exclusions="No religion",
        opening_message=values.pop("opening_message", "Imagine a trolley."),
        **values,
    )


def _session(topic: Topic, user_id=None, outcome: str = "open") -> Session:
    return Session(
        id=uuid4(),
        topic_id=topic.id,
        user_id=user_id or uuid4(),
        status="IN_PROGRESS",
        outcome=outcome,
        goal_reached=False,
        awaiting_end_consent=False,
    )


def _dialogue(session: Session, *pairs: tuple[str, str]) -> list[DialogueMessage]:
    return [
        DialogueMessage(
            id=uuid4(),
            session_id=session.id,
            sender=sender,
            content=content,
            created_at=_T0 + timedelta(seconds=index),
        )
        for index, (sender, content) in enumerate(pairs)
    ]


def _lookup(session: Session, sender: str, content: str, *, request_id=None, at=0):
    return LookupMessage(
        id=uuid4(),
        session_id=session.id,
        sender=sender,
        content=content,
        request_id=request_id,
        created_at=_T0 + timedelta(seconds=at),
    )


def _install(monkeypatch, topic, session, messages, lookups):
    monkeypatch.setattr(
        message_crud,
        "load_owned_dialogue",
        AsyncMock(return_value=(session, topic, messages)),
    )
    monkeypatch.setattr(lookup_crud, "list_lookups", AsyncMock(return_value=lookups))
    monkeypatch.setattr(lookup, "course_api_key", AsyncMock(return_value="sk-course"))


def test_lookup_prompt_is_registered_and_metered_as_dialogue() -> None:
    prompt = prompt_for(PromptStage.DIALOGUE_LOOKUP)
    assert prompt.version.startswith("dialogue_lookup-")
    assert ai_usage.task_stage(LOOKUP_TASK_NAME) == "dialogue"
    assert limits_for(LOOKUP_TASK_NAME).max_tokens >= prompt.max_output_tokens


def test_record_includes_the_opening_once_and_keeps_the_latest_lines() -> None:
    topic = _topic()
    session = _session(topic)
    stored_opening = _dialogue(
        session, ("ai", "Imagine a trolley."), ("student", "I would pull it")
    )
    record = lookup.bounded_record(topic, stored_opening)
    assert record == "tutor: Imagine a trolley.\nstudent: I would pull it"

    without_opening = _dialogue(session, ("student", "I would pull it"))
    assert lookup.bounded_record(topic, without_opening).startswith(
        "tutor: Imagine a trolley.\n"
    )

    long = _dialogue(
        session, *[("student", f"answer {i} " + "x" * 50) for i in range(50)]
    )
    bounded = lookup.bounded_record(topic, long, limit=200)
    assert bounded.startswith("…\n")
    assert bounded.endswith("answer 49 " + "x" * 50)
    assert len(bounded) <= 200 + len("…\n")


def test_saved_pair_finds_the_answer_stored_for_a_request() -> None:
    topic = _topic()
    session = _session(topic)
    first, second = uuid4(), uuid4()
    lookups = [
        _lookup(session, "student", "What is utilitarianism?", request_id=first),
        _lookup(session, "ai", "It judges acts by outcomes.", at=1),
        _lookup(session, "student", "And deontology?", request_id=second, at=2),
    ]
    assert lookup.saved_pair(lookups, first) == (lookups[0], lookups[1])
    # The second question has no stored answer: it must be asked again.
    assert lookup.saved_pair(lookups, second) is None
    assert lookup.saved_pair(lookups, uuid4()) is None


def test_material_keeps_the_inquiry_focus_out_of_the_lookup() -> None:
    topic = _topic()
    material = json.loads(
        lookup.lookup_material(
            topic,
            record="tutor: hi",
            question="這是什麼意思",
            quote="效益主義",
            language="zh-TW",
        )
    )
    assert material["highlightedText"] == "效益主義"
    assert material["interfaceLanguage"] == "zh-TW"
    assert material["approvedInquiryBrief"]["exclusions"] == "No religion"
    assert "SECRET-FOCUS" not in json.dumps(material, ensure_ascii=False)
    # Each lookup stands alone: earlier lookups are never sent to the model.
    assert "previousLookups" not in material


async def test_ask_stores_question_and_answer_without_touching_the_dialogue(
    monkeypatch,
) -> None:
    topic = _topic()
    session = _session(topic)
    _install(monkeypatch, topic, session, [], [])
    saved: dict = {}

    async def save_lookup(_db, **values):
        saved.update(values)
        return (
            _lookup(session, "student", values["question"]),
            _lookup(session, "ai", values["answer"], at=1),
        )

    monkeypatch.setattr(lookup_crud, "save_lookup", save_lookup)
    save_exchange = AsyncMock()
    monkeypatch.setattr(message_crud, "save_exchange", save_exchange)
    client = AsyncMock()
    client.complete_object.return_value = {"answer": "  It means the greatest good.  "}
    db = AsyncMock()

    result = await lookup.ask_lookup(
        db,
        client,
        user_id=session.user_id,
        session_id=session.id,
        content="What is utilitarianism?",
        quote="utilitarianism",
        request_id=uuid4(),
        language="en",
    )

    assert result.answer.content == "It means the greatest good."
    assert result.remaining == lookup.MAX_LOOKUPS_PER_SESSION - 1
    assert saved["quote"] == "utilitarianism"
    assert saved["prompt_stage"] == "dialogue_lookup"
    kwargs = client.complete_object.await_args.kwargs
    assert kwargs["name"] == LOOKUP_TASK_NAME
    assert kwargs["api_key"] == "sk-course"
    save_exchange.assert_not_awaited()
    db.commit.assert_awaited()
    assert session.id not in lookup._BUSY


async def test_retry_with_the_same_request_replays_without_a_model_call(
    monkeypatch,
) -> None:
    topic = _topic()
    session = _session(topic, outcome="ended")
    request_id = uuid4()
    lookups = [
        _lookup(session, "student", "What is a trolley?", request_id=request_id),
        _lookup(session, "ai", "A small tram.", at=1),
    ]
    _install(monkeypatch, topic, session, [], lookups)
    client = AsyncMock()

    result = await lookup.ask_lookup(
        AsyncMock(),
        client,
        user_id=session.user_id,
        session_id=session.id,
        content="What is a trolley?",
        quote=None,
        request_id=request_id,
    )

    assert result.answer.content == "A small tram."
    client.complete_object.assert_not_awaited()


@pytest.mark.parametrize(
    ("outcome", "stage", "asked", "detail"),
    [
        ("ended", "conversation", 0, "Dialogue is not accepting lookups"),
        ("open", "summary", 0, "Dialogue is not accepting lookups"),
        (
            "open",
            "conversation",
            lookup.MAX_LOOKUPS_PER_SESSION,
            "Lookup limit reached",
        ),
    ],
)
async def test_closed_dialogue_or_spent_limit_rejects_before_the_model(
    monkeypatch, outcome, stage, asked, detail
) -> None:
    topic = _topic(stage=stage)
    session = _session(topic, outcome=outcome)
    lookups = [
        _lookup(session, "student", f"q{i}", request_id=uuid4(), at=i)
        for i in range(asked)
    ]
    _install(monkeypatch, topic, session, [], lookups)
    client = AsyncMock()

    with pytest.raises(HTTPException) as caught:
        await lookup.ask_lookup(
            AsyncMock(),
            client,
            user_id=session.user_id,
            session_id=session.id,
            content="q",
            quote=None,
            request_id=uuid4(),
        )

    assert caught.value.status_code == 400
    assert caught.value.detail == detail
    client.complete_object.assert_not_awaited()


async def test_a_second_lookup_while_one_is_running_conflicts(monkeypatch) -> None:
    topic = _topic()
    session = _session(topic)
    _install(monkeypatch, topic, session, [], [])
    lookup._BUSY.add(session.id)

    with pytest.raises(HTTPException) as caught:
        await lookup.ask_lookup(
            AsyncMock(),
            AsyncMock(),
            user_id=session.user_id,
            session_id=session.id,
            content="q",
            quote=None,
            request_id=uuid4(),
        )

    assert caught.value.status_code == 409


async def test_busy_check_happens_after_the_last_await(monkeypatch) -> None:
    """Another request can claim the session while the course key is loading."""
    topic = _topic()
    session = _session(topic)
    _install(monkeypatch, topic, session, [], [])

    async def key_while_another_lookup_starts(_db, _course_id, **_links):
        lookup._BUSY.add(session.id)
        return "sk-course"

    monkeypatch.setattr(lookup, "course_api_key", key_while_another_lookup_starts)
    client = AsyncMock()

    with pytest.raises(HTTPException) as caught:
        await lookup.ask_lookup(
            AsyncMock(),
            client,
            user_id=session.user_id,
            session_id=session.id,
            content="q",
            quote=None,
            request_id=uuid4(),
        )

    assert caught.value.status_code == 409
    client.complete_object.assert_not_awaited()


@pytest.mark.parametrize(("provider", "expected"), [(429, 503), (500, 502)])
async def test_model_failure_maps_to_gateway_errors_and_stores_nothing(
    monkeypatch, provider, expected
) -> None:
    topic = _topic()
    session = _session(topic)
    _install(monkeypatch, topic, session, [], [])
    save_lookup = AsyncMock()
    monkeypatch.setattr(lookup_crud, "save_lookup", save_lookup)
    client = AsyncMock()
    client.complete_object.side_effect = ModelCallError(provider)

    with pytest.raises(HTTPException) as caught:
        await lookup.ask_lookup(
            AsyncMock(),
            client,
            user_id=session.user_id,
            session_id=session.id,
            content="q",
            quote=None,
            request_id=uuid4(),
        )

    assert caught.value.status_code == expected
    save_lookup.assert_not_awaited()
    assert session.id not in lookup._BUSY


async def test_another_student_sees_a_missing_session(monkeypatch) -> None:
    monkeypatch.setattr(
        message_crud, "load_owned_dialogue", AsyncMock(return_value=None)
    )
    with pytest.raises(HTTPException) as caught:
        await lookup.read_lookups(AsyncMock(), user_id=uuid4(), session_id=uuid4())
    assert caught.value.status_code == 404


async def test_history_reports_remaining_and_closes_after_the_dialogue(
    monkeypatch,
) -> None:
    topic = _topic()
    session = _session(topic, outcome="completed")
    lookups = [
        _lookup(session, "student", "q", request_id=uuid4()),
        _lookup(session, "ai", "a", at=1),
    ]
    _install(monkeypatch, topic, session, [], lookups)

    history = await lookup.read_lookups(
        AsyncMock(), user_id=session.user_id, session_id=session.id
    )

    assert [m.content for m in history.messages] == ["q", "a"]
    assert history.remaining == lookup.MAX_LOOKUPS_PER_SESSION - 1
    assert history.can_ask is False


async def test_save_lookup_adds_question_then_answer_with_provenance() -> None:
    db = AsyncMock()
    db.add = lambda row: added.append(row)
    added: list[LookupMessage] = []

    question, answer = await lookup_crud.save_lookup(
        db,
        session_id=uuid4(),
        question="What is X?",
        quote="X",
        request_id=uuid4(),
        answer="X is...",
        prompt_stage="dialogue_lookup",
        prompt_version="v1",
        model_id="test-model",
    )

    assert added == [question, answer]
    assert question.sender == "student" and question.quote == "X"
    assert question.generation_meta is None
    assert answer.sender == "ai" and answer.quote is None
    assert answer.created_at > question.created_at
    assert answer.generation_meta == {
        "prompt_stage": "dialogue_lookup",
        "prompt_version": "v1",
        "model_id": "test-model",
    }


def test_half_an_emoji_is_a_422_not_a_server_error() -> None:
    """The frontend must cut quotes by code point; a cut emoji is rejected here."""
    with pytest.raises(ValidationError):
        LookupRequest.model_validate(
            {"content": "q", "quote": "分享 \ud83d", "request_id": str(uuid4())}
        )


async def test_dialogue_deleted_during_the_model_call_is_a_404(monkeypatch) -> None:
    topic = _topic()
    session = _session(topic)
    _install(monkeypatch, topic, session, [], [])
    owned = AsyncMock(side_effect=[(session, topic, []), None])
    monkeypatch.setattr(message_crud, "load_owned_dialogue", owned)
    monkeypatch.setattr(
        lookup_crud,
        "save_lookup",
        AsyncMock(side_effect=IntegrityError("INSERT", {}, Exception("fk"))),
    )
    client = AsyncMock()
    client.complete_object.return_value = {"answer": "a"}

    with pytest.raises(HTTPException) as caught:
        await lookup.ask_lookup(
            AsyncMock(),
            client,
            user_id=session.user_id,
            session_id=session.id,
            content="q",
            quote=None,
            request_id=uuid4(),
        )

    assert caught.value.status_code == 404
    assert session.id not in lookup._BUSY
