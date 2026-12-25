"""Reply streaming: the visible reply reaches the client while the model writes it."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.schemas.dialogue import StreamDone
from app.services import dialogue
from tests.unit.test_dialogue_contract import decode_events
from tests.unit.test_dialogue_turn import (
    HINT,
    PLANNING,
    VALIDITY_NO,
    VALIDITY_NO_REASON,
    VALIDITY_YES,
    ScriptedClient,
    _prompts,
    _status,
    _topic,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class StreamingClient(ScriptedClient):
    """ScriptedClient whose reply calls stream the JSON a few characters at a time."""

    def __init__(self, *responses: dict) -> None:
        super().__init__(*responses)
        self.streamed: list[str] = []

    async def stream_object(self, *, name: str, on_content, **_: Any) -> dict:
        self.calls.append(name)
        self.streamed.append(name)
        result = self._responses.pop(0)
        raw = json.dumps(result, ensure_ascii=False)
        for start in range(0, len(raw), 4):
            await on_content(raw[start : start + 4])
        return result


async def _run(
    client: ScriptedClient,
    pieces: list[str] | None,
    stages: list[str] | None = None,
):
    from app.services.dialogue_turn import run_turn

    async def collect(piece: str) -> None:
        assert pieces is not None
        pieces.append(piece)

    async def report(stage: str) -> None:
        assert stages is not None
        stages.append(stage)

    return await run_turn(
        client,
        prompts=_prompts(),
        topic=_topic(),
        question="Why?",
        latest="Because it is fair.",
        transcript_material="transcript",
        previous_progress=None,
        exchange=3,
        model_id="openai/gpt-6-luna",
        validity_model="openai/gpt-6-luna",
        on_reply_text=None if pieces is None else collect,
        on_progress=None if stages is None else report,
    )


async def test_planning_reply_streams_only_its_content_field() -> None:
    client = StreamingClient(VALIDITY_YES, _status(), PLANNING)
    pieces: list[str] = []

    turn = await _run(client, pieces)

    assert client.calls == ["dialogue_validity", "dialogue_status", "dialogue_planning"]
    assert client.streamed == ["dialogue_planning"]
    assert len(pieces) > 1
    assert "".join(pieces) == PLANNING["content"] == turn.reply


async def test_reason_hint_streams_its_hint_field() -> None:
    client = StreamingClient(VALIDITY_NO_REASON, HINT)
    pieces: list[str] = []

    turn = await _run(client, pieces)

    assert client.streamed == ["dialogue_ask_for_reason"]
    assert "".join(pieces) == HINT["hint"] == turn.reply


async def test_off_topic_explanation_is_not_streamed() -> None:
    client = StreamingClient(VALIDITY_NO)
    pieces: list[str] = []

    turn = await _run(client, pieces)

    assert client.streamed == []
    assert pieces == []
    assert turn.move == "unrelated_response"


async def test_without_a_text_sink_nothing_streams() -> None:
    client = StreamingClient(VALIDITY_YES, _status(), PLANNING)

    turn = await _run(client, None)

    assert client.streamed == []
    assert turn.reply == PLANNING["content"]


@pytest.mark.parametrize(
    ("responses", "expected"),
    [
        ((VALIDITY_YES, _status(), PLANNING), ["analyzing", "planning"]),
        ((VALIDITY_NO_REASON, HINT), ["planning"]),
        ((VALIDITY_NO,), []),
    ],
    ids=["valid", "no_reason", "off_topic"],
)
async def test_progress_stages_follow_the_calls_that_run(responses, expected) -> None:
    stages: list[str] = []
    pieces: list[str] = []

    async def order_check(piece: str) -> None:
        # Every stage is reported before the reply text starts.
        assert stages == expected
        pieces.append(piece)

    client = StreamingClient(*responses)
    from app.services.dialogue_turn import run_turn

    async def report(stage: str) -> None:
        stages.append(stage)

    await run_turn(
        client,
        prompts=_prompts(),
        topic=_topic(),
        question="Why?",
        latest="Because it is fair.",
        transcript_material="transcript",
        previous_progress=None,
        exchange=3,
        model_id="openai/gpt-6-luna",
        validity_model="openai/gpt-6-luna",
        on_reply_text=order_check,
        on_progress=report,
    )

    assert stages == expected


async def test_streamed_reply_is_still_validated() -> None:
    from app.services.model_client import ModelCallError

    too_long = {"method": "present_counterexample", "content": "x" * 1001}
    client = StreamingClient(VALIDITY_YES, _status(), too_long)
    pieces: list[str] = []

    with pytest.raises(ModelCallError):
        await _run(client, pieces)
    assert "".join(pieces) == too_long["content"]


# --- send_reply: the background task, the first-text gate, and SSE frames ---

MESSAGE_ID = uuid4()


class _Sessions:
    """Stands in for AsyncSessionLocal: every reply task gets a fresh AsyncMock."""

    def __init__(self) -> None:
        self.opened = 0

    def __call__(self) -> _Sessions:
        return self

    async def __aenter__(self) -> AsyncMock:
        self.opened += 1
        return AsyncMock()

    async def __aexit__(self, *_: object) -> bool:
        return False


def _done(text: str) -> StreamDone:
    return StreamDone(
        message_id=MESSAGE_ID,
        text=text,
        completed_turns=1,
        is_completed=False,
        awaiting_end_consent=False,
    )


def _install(monkeypatch: pytest.MonkeyPatch, ask) -> tuple[Any, _Sessions]:
    session = SimpleNamespace(id=uuid4(), outcome="open")
    topic = SimpleNamespace(
        id=uuid4(), stage="conversation", max_turns=10, course_id=uuid4()
    )
    sessions = _Sessions()
    monkeypatch.setattr(
        dialogue, "_owned", AsyncMock(return_value=(session, topic, []))
    )
    monkeypatch.setattr(dialogue, "course_api_key", AsyncMock(return_value="key"))
    monkeypatch.setattr(dialogue, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(dialogue, "_ask_and_store", ask)
    return session, sessions


async def _send(session) -> Any:
    return await dialogue.send_reply(
        AsyncMock(),
        SimpleNamespace(),
        user_id=uuid4(),
        session_id=session.id,
        content="Because it is fair.",
        request_id=uuid4(),
    )


async def _wire(frames) -> list[tuple[str, str]]:
    return decode_events("".join([frame async for frame in frames]))


def _text_of(events: list[tuple[str, str]]) -> str:
    return "".join(data for name, data in events if name == "message")


async def test_text_reaches_the_client_before_the_reply_is_saved(monkeypatch):
    release = asyncio.Event()
    saved = asyncio.Event()

    async def ask(db, client, *, on_text, on_progress, **_):
        await on_progress("planning")
        await on_text("Hello ")
        await on_text("there")
        await release.wait()
        await on_text(",\n\nfriend!")
        saved.set()
        return _done("Hello there,\n\nfriend!")

    session, sessions = _install(monkeypatch, ask)
    frames = await _send(session)

    started = decode_events(await anext(frames))
    assert started == [("progress", '{"stage": "understanding"}')]
    assert decode_events(await anext(frames)) == [("progress", '{"stage": "planning"}')]
    # The framer holds back the last character until it knows what follows.
    first = decode_events(await anext(frames))
    assert first == [("message", "Hello ther")]
    assert not saved.is_set()

    release.set()
    rest = decode_events("".join([frame async for frame in frames]))
    events = started + first + rest
    assert _text_of(events) == "Hello there,\n\nfriend!"
    assert events[-1][0] == "done"
    assert json.loads(events[-1][1])["message_id"] == str(MESSAGE_ID)
    assert sessions.opened == 1
    assert session.id not in dialogue._BUSY


async def test_stream_starts_before_any_model_call(monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()

    async def ask(db, client, **_):
        started.set()
        await release.wait()
        return _done("Fine")

    session, _ = _install(monkeypatch, ask)
    frames = await _send(session)

    # The first event arrives while the turn is still being analysed.
    first = decode_events(await anext(frames))
    assert first == [("progress", '{"stage": "understanding"}')]
    release.set()
    rest = await _wire(frames)
    assert [name for name, _ in rest] == ["message", "done"]


async def test_model_failure_before_any_text_is_an_error_event(monkeypatch):
    async def ask(db, client, *, on_progress, **_):
        await on_progress("analyzing")
        raise HTTPException(502, "Model call failed")

    session, _ = _install(monkeypatch, ask)

    events = await _wire(await _send(session))

    assert [name for name, _ in events] == ["progress", "progress", "error"]
    assert json.loads(events[-1][1]) == {"status": 502, "detail": "Model call failed"}
    assert session.id not in dialogue._BUSY


async def test_checks_without_a_model_call_still_fail_as_json(monkeypatch):
    async def ask(db, client, **_):
        raise AssertionError("must not start a reply")

    session, _ = _install(monkeypatch, ask)
    session.outcome = "completed"

    with pytest.raises(HTTPException) as caught:
        await _send(session)

    assert caught.value.status_code == 400
    assert session.id not in dialogue._BUSY


async def test_failure_after_text_ends_with_an_error_event(monkeypatch):
    async def ask(db, client, *, on_text, **_):
        await on_text("Partial reply")
        raise HTTPException(409, "Dialogue changed while replying")

    session, _ = _install(monkeypatch, ask)

    events = await _wire(await _send(session))

    assert [name for name, _ in events[:2]] == ["progress", "message"]
    assert events[-1][0] == "error"
    assert json.loads(events[-1][1]) == {
        "status": 409,
        "detail": "Dialogue changed while replying",
    }
    assert "done" not in [name for name, _ in events]
    assert session.id not in dialogue._BUSY


async def test_unexpected_failure_after_text_is_a_generic_error_event(monkeypatch):
    async def ask(db, client, *, on_text, **_):
        await on_text("Partial reply")
        raise RuntimeError("database went away")

    session, _ = _install(monkeypatch, ask)

    events = await _wire(await _send(session))

    assert json.loads(events[-1][1]) == {
        "status": 500,
        "detail": "Internal Server Error",
    }


async def test_unstreamed_reply_is_sent_whole(monkeypatch):
    text = "That is not about this question.\nReason: off topic"

    async def ask(db, client, **_):
        return _done(text)

    session, _ = _install(monkeypatch, ask)

    events = await _wire(await _send(session))

    assert events == [
        ("progress", '{"stage": "understanding"}'),
        ("message", text),
        ("done", events[-1][1]),
    ]


async def test_reply_is_saved_even_if_the_client_disconnects(monkeypatch):
    release = asyncio.Event()
    finished = asyncio.Event()

    async def ask(db, client, *, on_text, **_):
        await on_text("Hello there")
        await release.wait()
        finished.set()
        return _done("Hello there")

    session, _ = _install(monkeypatch, ask)
    before = set(dialogue._REPLY_TASKS)
    frames = await _send(session)
    (task,) = dialogue._REPLY_TASKS - before
    await anext(frames)  # progress
    await anext(frames)  # first text
    await frames.aclose()  # the student closed the tab

    assert session.id in dialogue._BUSY
    release.set()
    await asyncio.wait_for(task, 1)
    await asyncio.sleep(0)  # let the done callback run
    assert finished.is_set()
    assert session.id not in dialogue._BUSY
    assert task not in dialogue._REPLY_TASKS


# --- stream not accepted before any text: call once more without streaming ---


class RefusingStreamClient(StreamingClient):
    """stream_object fails (optionally after sending some text) with ``error``."""

    def __init__(self, error: Exception, *responses: dict, send: str = "") -> None:
        super().__init__(*responses)
        self._error = error
        self._send = send

    async def stream_object(self, *, name: str, on_content, **_: Any) -> dict:
        self.calls.append(f"stream:{name}")
        if self._send:
            await on_content(self._send)
        raise self._error


@pytest.mark.parametrize(
    ("status_code", "reason"), [(400, None), (200, "not_a_stream")]
)
async def test_refused_stream_before_any_text_retries_without_streaming(
    status_code: int, reason: str | None
) -> None:
    from app.services.model_client import ModelCallError

    client = RefusingStreamClient(
        ModelCallError(status_code, reason=reason), VALIDITY_YES, _status(), PLANNING
    )
    pieces: list[str] = []

    turn = await _run(client, pieces)

    assert client.calls == [
        "dialogue_validity",
        "dialogue_status",
        "stream:dialogue_planning",
        "dialogue_planning",
    ]
    assert pieces == []
    assert turn.reply == PLANNING["content"]


async def test_stream_failure_after_text_was_sent_is_not_retried() -> None:
    from app.services.model_client import ModelCallError

    client = RefusingStreamClient(
        ModelCallError(400), VALIDITY_YES, _status(), send='{"content":"Hello'
    )
    pieces: list[str] = []

    with pytest.raises(ModelCallError):
        await _run(client, pieces)

    assert "".join(pieces) == "Hello"
    assert client.calls[-1] == "stream:dialogue_planning"


async def test_stream_timeout_is_not_retried() -> None:
    from app.services.model_client import ModelTimeoutError

    client = RefusingStreamClient(
        ModelTimeoutError(), VALIDITY_YES, _status(), PLANNING
    )

    with pytest.raises(ModelTimeoutError):
        await _run(client, [])

    assert client.calls.count("dialogue_planning") == 0
    assert client.calls[-1] == "stream:dialogue_planning"


@pytest.mark.parametrize("status_code", [401, 402, 429, 502, 503, None])
async def test_other_provider_failures_are_not_retried(status_code) -> None:
    from app.services.model_client import ModelCallError

    client = RefusingStreamClient(
        ModelCallError(status_code), VALIDITY_YES, _status(), PLANNING
    )

    with pytest.raises(ModelCallError) as caught:
        await _run(client, [])

    assert caught.value.status_code == status_code
    assert client.calls[-1] == "stream:dialogue_planning"


async def test_fallback_gets_only_the_time_the_stream_left(monkeypatch) -> None:
    from app.services import dialogue_turn
    from app.services.model_client import ModelCallError

    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(
        dialogue_turn, "time", SimpleNamespace(monotonic=lambda: clock.now)
    )
    timeouts: list[float | None] = []

    class SlowRefusal(RefusingStreamClient):
        async def stream_object(self, **kwargs: Any) -> dict:
            clock.now += 100
            return await super().stream_object(**kwargs)

        async def complete_object(self, *, timeout_s=None, **kwargs: Any) -> dict:
            timeouts.append(timeout_s)
            return await super().complete_object(**kwargs)

    client = SlowRefusal(ModelCallError(400), VALIDITY_YES, _status(), PLANNING)
    await _run(client, [])

    # Validity and status keep their own limit; 120 s - 100 s is left here.
    assert timeouts == [None, None, 20]


async def test_no_fallback_once_the_shared_time_is_spent(monkeypatch) -> None:
    from app.services import dialogue_turn
    from app.services.model_client import ModelCallError, ModelTimeoutError

    monkeypatch.setattr(dialogue_turn, "STREAM_TOTAL_TIMEOUT_S", 0.0)
    client = RefusingStreamClient(
        ModelCallError(400), VALIDITY_YES, _status(), PLANNING
    )

    with pytest.raises(ModelTimeoutError):
        await _run(client, [])

    assert client.calls[-1] == "stream:dialogue_planning"


# --- failures after the 200 status still reach the metrics ---


def _failures(status_code: int) -> float:
    from app.core.metrics import STREAM_FAILURES

    return STREAM_FAILURES.labels(
        dialogue.STREAM_HANDLER, "POST", str(status_code)
    )._value.get()


async def test_failure_is_counted_even_if_the_client_disconnects(monkeypatch):
    release = asyncio.Event()

    async def ask(db, client, **_):
        await release.wait()
        raise HTTPException(502, "Model call failed")

    session, _ = _install(monkeypatch, ask)
    running = set(dialogue._REPLY_TASKS)
    before = _failures(502)
    frames = await _send(session)
    (task,) = dialogue._REPLY_TASKS - running
    await anext(frames)
    await frames.aclose()
    release.set()
    await asyncio.wait_for(task, 1)

    assert _failures(502) == before + 1


async def test_saved_reply_is_not_counted_as_a_failure(monkeypatch):
    async def ask(db, client, **_):
        return _done("Fine")

    session, _ = _install(monkeypatch, ask)
    before = [_failures(code) for code in (500, 502, 503)]
    await _wire(await _send(session))

    assert [_failures(code) for code in (500, 502, 503)] == before
