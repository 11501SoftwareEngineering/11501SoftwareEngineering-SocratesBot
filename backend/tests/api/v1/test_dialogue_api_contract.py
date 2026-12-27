"""Real ASGI routes and lifecycle services with in-memory persistence boundaries."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.enums import UserRole
from app.crud import message as message_crud
from app.schemas.inquiry import InquiryFields, InquirySetupResponse
from app.services import dialogue, inquiry
from tests.api.v1.test_report_routes import _install, _login, _Memory
from tests.unit.test_dialogue_contract import decode_events
from tests.unit.test_dialogue_turn import _ready_progress


def test_ready_complete_report_start_poll_and_ready_reuse(
    auth_client, store, course_route_db, monkeypatch
):
    bearer, owner = _login(auth_client, store, "contract-owner", UserRole.USER)
    memory = _Memory()
    memory.session.user_id = owner.id
    memory.session.outcome = "open"
    memory.session.status = "IN_PROGRESS"
    memory.session.goal_reached = True
    memory.session.awaiting_end_consent = True
    _install(monkeypatch, course_route_db, memory)
    monkeypatch.setattr(
        dialogue, "_owned", AsyncMock(return_value=(memory.session, memory.topic, []))
    )

    monkeypatch.setattr(
        message_crud, "lock_session", AsyncMock(return_value=memory.session)
    )
    monkeypatch.setattr(message_crud, "count_student_turns", AsyncMock(return_value=3))

    async def save_end(_db, **values):
        for key in ("outcome", "status", "goal_reached", "awaiting_end_consent"):
            setattr(memory.session, key, values[key])

    monkeypatch.setattr(message_crud, "save_end", save_end)
    headers = {"Authorization": bearer}
    path = f"/api/v1/sessions/{memory.session.id}"
    assert auth_client.post(path + "/report", headers=headers).status_code == 409
    continued = auth_client.post(
        path + "/end", headers=headers, json={"action": "continue"}
    )
    assert continued.json()["session_status"] == "open"
    assert (
        memory.session.goal_reached is True
        and memory.session.awaiting_end_consent is False
    )
    # A latched goal and three answers alone cannot bypass current evidence.
    for action in ("finish", "complete"):
        rejected = auth_client.post(
            path + "/end", headers=headers, json={"action": action}
        )
        assert rejected.status_code == 409
        assert rejected.json()["detail"] == "Inquiry milestones are not met"
        assert memory.session.outcome == "open"
        assert not memory.reports_scheduled
    memory.session.generation_meta = {"progress": _ready_progress()}
    memory.session.generation_meta["progress"]["coreAssessment"].update(
        addressed=False, gaps=["The actual core challenge has not been answered."]
    )
    for action in ("finish", "complete"):
        rejected = auth_client.post(
            path + "/end", headers=headers, json={"action": action}
        )
        assert rejected.status_code == 409
        assert rejected.json()["detail"] == "Inquiry core question is not resolved"
        assert memory.session.outcome == "open"
        assert not memory.reports_scheduled
    memory.session.generation_meta = {"progress": _ready_progress()}
    completed = auth_client.post(
        path + "/end", headers=headers, json={"action": "complete"}
    )
    assert completed.json()["session_status"] == "completed"
    assert len(memory.reports_scheduled) == 1
    assert (
        auth_client.get(path + "/report", headers=headers).json()["report_status"]
        == "pending"
    )
    started = auth_client.post(path + "/report", headers=headers)
    assert started.json() == {"report_status": "pending", "report": None}
    memory.attempts[-1].lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
    assert auth_client.post(path + "/report", headers=headers).json() == started.json()
    assert len(memory.reports_scheduled) == 1
    memory.attempts[-1].status = "ready"
    memory.attempts[-1].result_json = {
        "viewpoint_summary": "A qualified position",
        "evidence_status": "partial",
    }
    ready = auth_client.get(path + "/report", headers=headers)
    assert ready.json()["report_status"] == "ready"
    assert auth_client.post(path + "/report", headers=headers).json() == ready.json()
    assert len(memory.reports_scheduled) == 1


@pytest.mark.parametrize(
    ("code", "detail"),
    [
        (400, "Turn cap reached"),
        (404, "Session not found"),
        (409, "Another reply is in progress"),
        (413, "Latest message exceeds the dialogue context budget"),
        (502, "Model call failed"),
        (503, "Configured model tokenizer is not supported"),
    ],
)
def test_stream_preflight_errors_are_json_not_sse(
    auth_client, store, course_route_db, monkeypatch, code, detail
):
    bearer, _ = _login(auth_client, store, "errors", UserRole.USER)
    monkeypatch.setattr(
        dialogue, "send_reply", AsyncMock(side_effect=HTTPException(code, detail))
    )
    response = auth_client.post(
        f"/api/v1/sessions/{uuid4()}/messages/stream",
        headers={"Authorization": bearer},
        json={"content": "A reason", "request_id": str(uuid4())},
    )
    assert response.status_code == code
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": detail}


def test_actual_stream_response_and_committed_replay(
    auth_client, store, course_route_db, monkeypatch
):
    bearer, _owner = _login(auth_client, store, "replay", UserRole.USER)
    session_id, request_id, reply_id = uuid4(), uuid4(), uuid4()
    session = SimpleNamespace(
        id=session_id,
        outcome="open",
        awaiting_end_consent=True,
        goal_reached=True,
        generation_meta={},
    )
    messages = [
        SimpleNamespace(request_id=request_id, sender="student"),
        SimpleNamespace(
            request_id=None, sender="ai", id=reply_id, content="first\nlast\n"
        ),
    ]
    monkeypatch.setattr(
        message_crud,
        "load_owned_dialogue",
        AsyncMock(return_value=(session, SimpleNamespace(), messages)),
    )
    inference = AsyncMock(side_effect=AssertionError("Replay must not infer"))
    monkeypatch.setattr(dialogue, "_ask_and_store", inference)
    response = auth_client.post(
        f"/api/v1/sessions/{session_id}/messages/stream",
        headers={"Authorization": bearer},
        json={"content": "A reason", "request_id": str(request_id)},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = decode_events(response.text)
    assert events[0] == ("message", "first\nlast\n")
    import json

    done = json.loads(events[-1][1])
    assert done["can_finish_early"] is False
    assert done["awaiting_end_consent"] is False
    inference.assert_not_awaited()


def _streaming_dialogue(monkeypatch, ask):
    """A dialogue whose reply task runs ``ask`` with a fresh mocked DB session."""
    from tests.unit.test_dialogue_streaming import _Sessions

    session = SimpleNamespace(id=uuid4(), outcome="open")
    topic = SimpleNamespace(
        id=uuid4(), stage="conversation", max_turns=10, course_id=uuid4()
    )
    monkeypatch.setattr(
        message_crud,
        "load_owned_dialogue",
        AsyncMock(return_value=(session, topic, [])),
    )
    monkeypatch.setattr(dialogue, "course_api_key", AsyncMock(return_value="key"))
    monkeypatch.setattr(dialogue, "AsyncSessionLocal", _Sessions())
    monkeypatch.setattr(dialogue, "_ask_and_store", ask)
    return session


def test_stream_sends_reply_pieces_then_done(
    auth_client, store, course_route_db, monkeypatch
):
    from app.schemas.dialogue import StreamDone

    bearer, _ = _login(auth_client, store, "streamer", UserRole.USER)
    message_id = uuid4()

    async def ask(db, client, *, on_text, **_):
        for piece in ["What if ", "the rule\n", "\nchanged?"]:
            await on_text(piece)
        return StreamDone(
            message_id=message_id,
            text="What if the rule\n\nchanged?",
            completed_turns=1,
            is_completed=False,
            awaiting_end_consent=False,
        )

    session = _streaming_dialogue(monkeypatch, ask)
    response = auth_client.post(
        f"/api/v1/sessions/{session.id}/messages/stream",
        headers={"Authorization": bearer},
        json={"content": "A reason", "request_id": str(uuid4())},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    events = decode_events(response.text)
    assert "".join(data for name, data in events if name == "message") == (
        "What if the rule\n\nchanged?"
    )
    assert events[-1][0] == "done"
    assert json.loads(events[-1][1])["message_id"] == str(message_id)
    assert session.id not in dialogue._BUSY


def test_stream_failure_after_text_is_an_sse_error_event(
    auth_client, store, course_route_db, monkeypatch, telemetry
):
    from opentelemetry.trace import SpanKind, StatusCode

    bearer, _ = _login(auth_client, store, "stream-fail", UserRole.USER)

    async def ask(db, client, *, on_text, **_):
        await on_text("Half a reply")
        raise HTTPException(502, "Model call failed")

    session = _streaming_dialogue(monkeypatch, ask)
    failed = (
        f'stream_failures_total{{handler="{dialogue.STREAM_HANDLER}",'
        'method="POST",status="502"} '
    )

    def failures() -> float:
        lines = auth_client.get("/metrics").text.splitlines()
        return float(next(x for x in lines if x.startswith(failed)).split()[-1])

    before = failures()
    response = auth_client.post(
        f"/api/v1/sessions/{session.id}/messages/stream",
        headers={"Authorization": bearer},
        json={"content": "A reason", "request_id": str(uuid4())},
    )

    assert response.status_code == 200
    events = decode_events(response.text)
    assert events[-1][0] == "error"
    assert json.loads(events[-1][1]) == {"status": 502, "detail": "Model call failed"}
    assert session.id not in dialogue._BUSY
    # The HTTP status is 200, so the failure is counted and traced separately.
    assert failures() == before + 1
    span = next(
        s
        for s in telemetry.spans.get_finished_spans()
        if s.kind is SpanKind.SERVER and s.name == f"POST {dialogue.STREAM_HANDLER}"
    )
    assert span.status.status_code is StatusCode.ERROR
    assert span.attributes["error.type"] == "502"


def test_stream_model_failure_is_an_sse_error_after_progress(
    auth_client, store, course_route_db, monkeypatch
):
    bearer, _ = _login(auth_client, store, "stream-model-fail", UserRole.USER)

    async def ask(db, client, **_):
        raise HTTPException(413, "Latest message exceeds the dialogue context budget")

    session = _streaming_dialogue(monkeypatch, ask)
    response = auth_client.post(
        f"/api/v1/sessions/{session.id}/messages/stream",
        headers={"Authorization": bearer},
        json={"content": "A reason", "request_id": str(uuid4())},
    )

    assert response.status_code == 200
    events = decode_events(response.text)
    assert events[0] == ("progress", '{"stage": "understanding"}')
    assert events[-1][0] == "error"
    assert json.loads(events[-1][1]) == {
        "status": 413,
        "detail": "Latest message exceeds the dialogue context budget",
    }


def test_setup_serializes_missing_values_as_omitted(
    auth_client, store, course_route_db, monkeypatch
):
    bearer, _ = _login(auth_client, store, "setup-teacher", UserRole.TEACHER)
    topic_id = uuid4()
    monkeypatch.setattr(
        inquiry,
        "get_inquiry_setup",
        AsyncMock(
            return_value=InquirySetupResponse(
                topic_id=topic_id,
                course_id=uuid4(),
                topic_status="setup",
                setup=InquiryFields(),
            )
        ),
    )
    response = auth_client.get(
        f"/api/v1/topics/{topic_id}/setup", headers={"Authorization": bearer}
    )
    assert response.status_code == 200
    assert response.json()["setup"] == {"exclusions": "unspecified"}
    assert "model_id" not in response.json()


def test_stream_uses_the_students_preferred_language(
    auth_client, store, course_route_db, monkeypatch
):
    bearer, _ = _login(auth_client, store, "lang-student", UserRole.USER)
    headers = {"Authorization": bearer}
    send = AsyncMock(side_effect=HTTPException(404, "Session not found"))
    monkeypatch.setattr(dialogue, "send_reply", send)
    path = f"/api/v1/sessions/{uuid4()}/messages/stream"
    body = {"content": "A reason", "request_id": str(uuid4())}

    auth_client.post(path, headers=headers, json=body)
    assert send.call_args.kwargs["language"] == "zh-TW"

    patched = auth_client.patch(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"preferred_language": "en"},
    )
    assert patched.status_code == 200
    auth_client.post(path, headers=headers, json=body)
    assert send.call_args.kwargs["language"] == "en"

    read = AsyncMock(side_effect=HTTPException(404, "Session not found"))
    monkeypatch.setattr(dialogue, "read_history", read)
    history_path = f"/api/v1/sessions/{uuid4()}/messages"
    auth_client.get(history_path, headers=headers)
    assert read.call_args.kwargs["language"] == "en"
    patched = auth_client.patch(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"preferred_language": "es"},
    )
    assert patched.status_code == 200
    auth_client.get(history_path, headers=headers)
    assert read.call_args.kwargs["language"] == "es"


def test_history_original_skips_opening_translation(
    auth_client, store, course_route_db, monkeypatch
):
    """Students can fall back to the original opening when translation fails."""
    bearer, _ = _login(auth_client, store, "original-student", UserRole.USER)
    headers = {"Authorization": bearer}
    patched = auth_client.patch(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"preferred_language": "en"},
    )
    assert patched.status_code == 200
    read = AsyncMock(side_effect=HTTPException(404, "Session not found"))
    monkeypatch.setattr(dialogue, "read_history", read)
    history_path = f"/api/v1/sessions/{uuid4()}/messages"

    auth_client.get(history_path, headers=headers, params={"original": "true"})
    assert read.call_args.kwargs["language"] is None

    auth_client.get(history_path, headers=headers, params={"original": "false"})
    assert read.call_args.kwargs["language"] == "en"
