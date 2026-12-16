"""Teacher discussion about the class summary grouping, and guided regrouping."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.enums import UserRole
from app.core.prompts import PromptStage, prompt_for
from app.crud import report as report_crud
from app.schemas.summary import DISCUSSION_REPLY_LIMIT, GUIDANCE_LIMIT
from app.services import report_runner, summary_discussion, summary_runner
from app.services.model_client import ModelCallError, ModelTimeoutError
from tests.api.v1.conftest import FakeStore
from tests.api.v1.test_summary_routes import READY, _install, _login, _Memory


@pytest.fixture(autouse=True)
def _personal_reports_are_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Discussing or regrouping the class summary never changes a personal report."""

    def forbidden(*_args, **_kwargs):
        raise AssertionError("a personal report must not change here")

    for name in (
        "insert_pending",
        "mark_processing",
        "extend_lease",
        "mark_ready",
        "mark_failed",
        "save_source",
    ):
        monkeypatch.setattr(report_crud, name, forbidden)
    monkeypatch.setattr(report_runner, "schedule", forbidden)


class _FakeModel:
    def __init__(self, result: dict | None = None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    async def complete_object(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def _summary_ready(memory: _Memory, teacher, *, guidance: str | None = None):
    """A version-2 draft whose only group holds the one ready report."""
    memory.topic.stage = "summary"
    memory.instructor_id = teacher.id
    ready = memory.add_attempt("ready", dict(READY))
    memory.draft = SimpleNamespace(
        id=uuid4(),
        topic_id=memory.topic.id,
        version=2,
        body={
            "status": "draft",
            "overview": "The class compared two accounts.",
            "viewpoint_summary": "Most kept the claim.",
            "denominator": 1,
            "groups": [
                {
                    "name": "Keeps the claim",
                    "conditions": "kept the first claim",
                    "count": 1,
                    "percentage": 100,
                    "report_ids": [str(ready.id)],
                }
            ],
            "ungrouped_report_ids": [],
            "native_synthesis": {}
            if guidance is None
            else {"teacherGuidance": guidance},
            "published": None,
            "published_version": None,
        },
    )
    return ready


def _messages(*turns: tuple[str, str]) -> dict:
    return {"messages": [{"role": role, "content": text} for role, text in turns]}


def test_discussion_answers_from_the_latest_grouping_without_saving(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    ready = _summary_ready(memory, teacher)
    _install(monkeypatch, course_route_db, memory)
    model = _FakeModel(
        {
            "reply": "**report_1** keeps the claim for safety reasons.",
            "regroup_instruction": "  Split the group by safety and fairness reasons.  ",
        }
    )
    monkeypatch.setattr(summary_discussion, "client", model)
    monkeypatch.setattr(
        summary_discussion, "course_api_key", AsyncMock(return_value="sk-course")
    )

    response = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary/discuss",
        headers={"Authorization": bearer},
        json=_messages(
            ("teacher", "Why is there only one group?"),
            ("assistant", "Every report kept the first claim."),
            ("teacher", "  Could we split it?  "),
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 2
    assert "report_1" not in body["reply"]
    assert "**" not in body["reply"]
    assert body["reply"].endswith("keeps the claim for safety reasons.")
    assert (
        body["regroup_instruction"] == "Split the group by safety and fairness reasons."
    )
    call = model.calls[0]
    assert call["name"] == "summary_discussion"
    assert call["api_key"] == "sk-course"
    material = json.loads(call["material"])
    assert material["currentSummary"]["groups"] == [
        {
            "label": "Keeps the claim",
            "description": "kept the first claim",
            "reportIds": ["report_1"],
        }
    ]
    assert [r["reportId"] for r in material["reports"]] == ["report_1"]
    assert material["conversation"][-1] == {
        "role": "teacher",
        "content": "Could we split it?",
    }
    assert str(ready.id) not in call["material"]
    # Discussion never stores a version or starts a job.
    assert set(memory.versions) == {2}
    assert not memory.summary_attempts
    assert not memory.summaries_scheduled


def test_discussion_returns_null_instruction_until_one_is_agreed(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    _summary_ready(memory, teacher)
    _install(monkeypatch, course_route_db, memory)
    monkeypatch.setattr(
        summary_discussion,
        "client",
        _FakeModel({"reply": "What would you split on?", "regroup_instruction": " "}),
    )
    monkeypatch.setattr(
        summary_discussion, "course_api_key", AsyncMock(return_value=None)
    )

    response = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary/discuss",
        headers={"Authorization": bearer},
        json=_messages(("teacher", "I am not happy with this grouping.")),
    )

    assert response.status_code == 200
    assert response.json()["regroup_instruction"] is None


@pytest.mark.parametrize(
    "case,code",
    [
        ("conversation_stage", 400),
        ("assistant_last", 422),
        ("blank_turn", 422),
        ("outsider", 403),
        ("rate_limited", 503),
        ("timeout", 504),
        ("bad_output", 502),
        ("emphasis_only_output", 502),
        ("long_teacher_turn", 422),
        ("too_long_assistant_turn", 422),
    ],
)
def test_discussion_rejections(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    code: int,
) -> None:
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    outsider, _ = _login(auth_client, store, "outsider", UserRole.TEACHER)
    memory = _Memory()
    _summary_ready(memory, teacher)
    if case == "conversation_stage":
        memory.topic.stage = "conversation"
    _install(monkeypatch, course_route_db, memory)
    model = _FakeModel({"reply": "Fine.", "regroup_instruction": ""})
    if case == "rate_limited":
        model.error = ModelCallError(429)
    if case == "timeout":
        model.error = ModelTimeoutError()
    if case == "bad_output":
        model.result = {"reply": "  ", "regroup_instruction": ""}
    if case == "emphasis_only_output":
        # Blank once the Markdown is removed; returning "" would break the next turn.
        model.result = {"reply": "****", "regroup_instruction": ""}
    monkeypatch.setattr(summary_discussion, "client", model)
    monkeypatch.setattr(
        summary_discussion, "course_api_key", AsyncMock(return_value=None)
    )
    payload = _messages(("teacher", "Why these groups?"))
    if case == "assistant_last":
        payload = _messages(("teacher", "Why?"), ("assistant", "Because."))
    if case == "blank_turn":
        payload = _messages(("teacher", "   "))
    if case == "long_teacher_turn":
        payload = _messages(("teacher", "x" * (GUIDANCE_LIMIT + 1)))
    if case == "too_long_assistant_turn":
        payload = _messages(
            ("teacher", "Why?"),
            ("assistant", "x" * (DISCUSSION_REPLY_LIMIT + 1)),
            ("teacher", "And?"),
        )

    response = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary/discuss",
        headers={"Authorization": outsider if case == "outsider" else bearer},
        json=payload,
    )

    assert response.status_code == code
    assert not memory.summaries_scheduled


def _discussion_ready(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    reply: str,
):
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    _summary_ready(memory, teacher)
    _install(monkeypatch, course_route_db, memory)
    model = _FakeModel({"reply": reply, "regroup_instruction": ""})
    monkeypatch.setattr(summary_discussion, "client", model)
    monkeypatch.setattr(
        summary_discussion, "course_api_key", AsyncMock(return_value=None)
    )
    url = f"/api/v1/topics/{memory.topic.id}/summary/discuss"
    return bearer, url, model


def test_a_long_reply_can_be_sent_back_on_the_next_turn(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The panel resends every earlier reply, so a long one must not cause 422."""
    long_reply = "r" * 3000
    bearer, url, model = _discussion_ready(
        auth_client, store, course_route_db, monkeypatch, long_reply
    )

    first = auth_client.post(
        url,
        headers={"Authorization": bearer},
        json=_messages(("teacher", "Why these groups?")),
    )
    assert first.status_code == 200
    assert first.json()["reply"] == long_reply

    second = auth_client.post(
        url,
        headers={"Authorization": bearer},
        json=_messages(
            ("teacher", "Why these groups?"),
            ("assistant", first.json()["reply"]),
            ("teacher", "Shorter please."),
        ),
    )

    assert second.status_code == 200
    conversation = json.loads(model.calls[-1]["material"])["conversation"]
    # The reply the teacher is answering reaches the model whole.
    assert conversation[1] == {"role": "assistant", "content": long_reply}


def test_older_long_replies_are_shortened_for_the_model(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, url, model = _discussion_ready(
        auth_client, store, course_route_db, monkeypatch, "Fine."
    )
    older, latest = "a" * 3000, "b" * 3000

    response = auth_client.post(
        url,
        headers={"Authorization": bearer},
        json=_messages(
            ("teacher", "Why?"),
            ("assistant", older),
            ("teacher", "And then?"),
            ("assistant", latest),
            ("teacher", "OK."),
        ),
    )

    assert response.status_code == 200
    conversation = json.loads(model.calls[0]["material"])["conversation"]
    assert conversation[1]["content"] == "a" * GUIDANCE_LIMIT + "…"
    assert conversation[3]["content"] == latest


def test_a_reply_longer_than_the_limit_is_capped(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, url, _ = _discussion_ready(
        auth_client,
        store,
        course_route_db,
        monkeypatch,
        "r" * (DISCUSSION_REPLY_LIMIT + 500),
    )

    response = auth_client.post(
        url,
        headers={"Authorization": bearer},
        json=_messages(("teacher", "Why these groups?")),
    )

    assert response.status_code == 200
    assert len(response.json()["reply"]) == DISCUSSION_REPLY_LIMIT


def test_guidance_regroups_from_the_latest_grouping(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    ready = _summary_ready(memory, teacher)
    _install(monkeypatch, course_route_db, memory)

    blank = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary",
        headers={"Authorization": bearer},
        json={"guidance": "   "},
    )
    started = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary",
        headers={"Authorization": bearer},
        json={"guidance": "  Split the group by reason.  "},
    )

    assert blank.status_code == 422
    assert started.status_code == 200
    assert started.json()["preparation_status"] == "pending"
    assert len(memory.summaries_scheduled) == 1
    request = memory.summary_attempts[-1].request_json
    assert request["teacher_guidance"] == {
        "instruction": "Split the group by reason.",
        "previous_groups": [
            {
                "name": "Keeps the claim",
                "conditions": "kept the first claim",
                "report_ids": [str(ready.id)],
            }
        ],
    }
    _reports, material, encoded = summary_runner.prepare_request(request)
    assert material["teacherGuidance"] == {
        "instruction": "Split the group by reason.",
        "previousGroups": [
            {
                "label": "Keeps the claim",
                "description": "kept the first claim",
                "reportIds": ["report_1"],
            }
        ],
    }
    assert str(ready.id) not in encoded


def test_regenerating_without_guidance_sends_none(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    _summary_ready(memory, teacher)
    _install(monkeypatch, course_route_db, memory)

    started = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary",
        headers={"Authorization": bearer},
    )

    assert started.status_code == 200
    request = memory.summary_attempts[-1].request_json
    assert "teacher_guidance" not in request
    _reports, material, _encoded = summary_runner.prepare_request(request)
    assert "teacherGuidance" not in material


def test_teacher_sees_which_guidance_made_a_version(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    _summary_ready(memory, teacher, guidance="Split the group by reason.")
    _install(monkeypatch, course_route_db, memory)

    response = auth_client.get(
        f"/api/v1/topics/{memory.topic.id}/summary",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 200
    assert (
        response.json()["summary"]["teacher_guidance"] == "Split the group by reason."
    )


def test_guidance_rules_are_added_only_when_the_teacher_regroups() -> None:
    base = prompt_for(PromptStage.CLASS_SUMMARY)
    extra = prompt_for(PromptStage.CLASS_SUMMARY_GUIDANCE)

    plain = summary_runner.summary_prompt({"reports": []})
    guided = summary_runner.summary_prompt(
        {"teacher_guidance": {"instruction": "Split by reason."}}
    )

    # A normal summary keeps the original class_summary prompt untouched.
    assert plain == (base.instructions, base.version)
    assert "teacherGuidance" not in base.instructions
    assert guided == (
        f"{base.instructions}\n{extra.instructions}",
        f"{base.version}+{extra.version}",
    )
