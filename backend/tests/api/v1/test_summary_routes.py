"""Class-summary API tests. Model preparation is never started."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.enums import UserRole
from app.crud import course as course_crud
from app.crud import session as session_crud
from app.crud import summary as summary_crud
from app.crud import topic as topic_crud
from app.models.session import Session
from app.models.topic import Topic
from app.services import summary_runner
from tests.api.v1.conftest import FakeStore, bearer_from, seed_user
from tests.unit.test_central_synthesis import metadata
from tests.unit.test_report_adapter import inputs

READY = {
    "viewpoint_summary": "kept the earlier claim",
    "final_viewpoint": "the second account is narrower",
    "viewpoint_status": "revised",
    "evidence_status": "partial",
}


def _login(client: TestClient, store: FakeStore, account: str, role: UserRole):
    user = seed_user(store, account_id=account, role=role, name="Ada")
    response = client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": "password1"},
    )
    assert response.status_code == 200
    return bearer_from(response), user


class _Memory:
    def __init__(self) -> None:
        self.topic = SimpleNamespace(
            id=uuid4(),
            course_id=uuid4(),
            stage="conversation",
            model_id="openai/gpt-4o-mini",
            content_language="en",
        )
        self.topic.__dict__.update(vars(inputs()[1]))
        self.session = SimpleNamespace(
            id=uuid4(),
            user_id=None,
            topic_id=self.topic.id,
            outcome="completed",
        )
        self.attempts: list[SimpleNamespace] = []
        self.summary_attempts: list[SimpleNamespace] = []
        self.draft: SimpleNamespace | None = None
        self.versions: dict[int, SimpleNamespace] = {}
        self.summaries_scheduled: list = []
        self.instructor_id = None
        self.member_ids: set = set()

    def add_attempt(self, status: str, body: dict | None) -> SimpleNamespace:
        row = SimpleNamespace(
            id=uuid4(),
            session_id=self.session.id,
            status=status,
            result_json=body,
        )
        self.attempts.append(row)
        return row


def _install(monkeypatch: pytest.MonkeyPatch, db: AsyncMock, memory: _Memory) -> None:
    async def get(model, ident):
        if model is Topic and ident == memory.topic.id:
            return memory.topic
        if model is Session and ident == memory.session.id:
            return memory.session
        return None

    db.get.side_effect = get

    async def is_instructor(_db, *, course_id, teacher_id):
        return (
            course_id == memory.topic.course_id and teacher_id == memory.instructor_id
        )

    async def is_member(_db, *, user_id, course_id):
        return course_id == memory.topic.course_id and user_id in memory.member_ids

    async def ready_bodies(_db, topic_id):
        assert topic_id == memory.topic.id
        ready = [
            row
            for row in memory.attempts
            if row.status == "ready" and row.result_json is not None
        ]
        return (
            []
            if not ready
            else [
                {
                    "report_id": str(ready[-1].id),
                    "session_id": str(memory.session.id),
                    "metadata": metadata(),
                }
            ]
        )

    async def latest_attempt(_db, topic_id):
        rows = [row for row in memory.summary_attempts if row.topic_id == topic_id]
        return rows[-1] if rows else None

    async def insert_attempt(_db, *, topic_id, request_json):
        row = SimpleNamespace(
            id=uuid4(), topic_id=topic_id, status="pending", request_json=request_json
        )
        memory.summary_attempts.append(row)
        return row

    if memory.draft is not None:
        memory.versions[memory.draft.version] = memory.draft

    def _for_topic(topic_id):
        return [row for row in memory.versions.values() if row.topic_id == topic_id]

    def _latest(topic_id):
        rows = _for_topic(topic_id)
        return max(rows, key=lambda row: row.version) if rows else None

    async def latest_summary(_db, topic_id, *, fresh=False):
        return _latest(topic_id)

    async def summary_versions(_db, topic_id, *, fresh=False):
        return sorted(_for_topic(topic_id), key=lambda row: row.version)

    async def summary_version(_db, topic_id, version):
        row = memory.versions.get(version)
        if row is None or row.topic_id != topic_id:
            return None
        return row

    async def upsert_summary_version(_db, *, topic_id, version, body):
        row = memory.versions.get(version)
        if row is None or row.topic_id != topic_id:
            row = SimpleNamespace(
                id=uuid4(), topic_id=topic_id, version=version, body=body
            )
        else:
            row.body = body
        memory.versions[version] = row
        memory.draft = _latest(topic_id)
        return row

    async def published_document(_db, topic_id):
        row = _latest(topic_id)
        return None if row is None else row.body.get("published")

    async def published_version(_db, topic_id):
        row = _latest(topic_id)
        return None if row is None else row.body.get("published_version")

    async def lock_topic(_db, topic_id):
        assert topic_id == memory.topic.id
        return memory.topic

    async def delete(row):
        del memory.versions[row.version]

    db.delete.side_effect = delete
    monkeypatch.setattr(course_crud, "is_course_instructor", is_instructor)
    monkeypatch.setattr(session_crud, "is_course_member", is_member)
    monkeypatch.setattr(summary_crud, "ready_native_reports", ready_bodies)
    monkeypatch.setattr(
        summary_crud, "has_open_dialogues", AsyncMock(return_value=False)
    )
    monkeypatch.setattr(summary_crud, "latest_attempt", latest_attempt)
    monkeypatch.setattr(summary_crud, "insert_attempt", insert_attempt)
    monkeypatch.setattr(summary_crud, "latest_summary", latest_summary)
    monkeypatch.setattr(summary_crud, "summary_versions", summary_versions)
    monkeypatch.setattr(summary_crud, "summary_version", summary_version)
    monkeypatch.setattr(summary_crud, "upsert_summary_version", upsert_summary_version)
    monkeypatch.setattr(summary_crud, "published_document", published_document)
    monkeypatch.setattr(summary_crud, "published_version", published_version)
    monkeypatch.setattr(topic_crud, "lock_topic", lock_topic)
    monkeypatch.setattr(
        summary_runner,
        "schedule",
        lambda attempt_id: memory.summaries_scheduled.append(attempt_id),
    )


def test_summary_publish_stays_stable_until_withdraw(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    teacher_bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    student_bearer, student = _login(auth_client, store, "student1", UserRole.USER)
    outsider_bearer, _outsider = _login(
        auth_client, store, "outsider", UserRole.TEACHER
    )
    memory = _Memory()
    memory.instructor_id = teacher.id
    memory.member_ids.add(student.id)
    memory.session.user_id = student.id
    memory.add_attempt("ready", dict(READY))
    memory.draft = SimpleNamespace(
        id=uuid4(),
        topic_id=memory.topic.id,
        version=1,
        body={
            "status": "reviewed",
            "native_synthesis": {"private_marker": "keep-across-versions"},
            "overview": "The class compared two accounts.",
            "viewpoint_summary": "Most revised the first claim.",
            "denominator": 2,
            "groups": [
                {
                    "name": "revised",
                    "conditions": "changed the claim",
                    "count": 1,
                    "percentage": 50,
                    "report_ids": ["report-1"],
                }
            ],
            "ungrouped_report_ids": ["report-2"],
            "published": None,
            "published_version": None,
        },
    )
    _install(monkeypatch, course_route_db, memory)

    started = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary",
        headers={"Authorization": teacher_bearer},
    )
    published = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary/publish",
        headers={"Authorization": teacher_bearer},
    )
    student_read = auth_client.get(
        f"/api/v1/topics/{memory.topic.id}/summary/published",
        headers={"Authorization": student_bearer},
    )
    edited = auth_client.patch(
        f"/api/v1/topics/{memory.topic.id}/summary",
        headers={"Authorization": teacher_bearer},
        json={
            "overview": "A later draft.",
            "viewpoint_summary": "Still the published claim.",
        },
    )
    student_again = auth_client.get(
        f"/api/v1/topics/{memory.topic.id}/summary/published",
        headers={"Authorization": student_bearer},
    )
    denied = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary/withdraw",
        headers={"Authorization": outsider_bearer},
    )
    withdrawn = auth_client.post(
        f"/api/v1/topics/{memory.topic.id}/summary/withdraw",
        headers={"Authorization": teacher_bearer},
    )
    after_withdraw = auth_client.get(
        f"/api/v1/topics/{memory.topic.id}/summary/published",
        headers={"Authorization": student_bearer},
    )

    assert started.status_code == 200
    assert started.json()["topic_status"] == "conversation"
    assert started.json()["preparation_status"] == "pending"
    assert memory.topic.stage == "conversation"
    assert memory.summaries_scheduled
    assert published.status_code == 200
    assert "native_synthesis" not in student_read.text
    assert "keep-across-versions" not in student_read.text
    assert (
        memory.versions[1].body["native_synthesis"]["private_marker"]
        == "keep-across-versions"
    )
    assert "report_ids" not in student_read.text
    assert "Ada" not in student_read.text
    assert (
        student_read.json()["summary"]["overview"] == "The class compared two accounts."
    )
    assert edited.status_code == 200
    assert edited.json()["summary"]["summary_status"] == "draft"
    assert (
        student_again.json()["summary"]["overview"]
        == "The class compared two accounts."
    )
    assert denied.status_code == 403
    assert withdrawn.status_code == 200
    assert after_withdraw.json()["summary"] is None
    assert memory.versions[1].body["status"] == "withdrawn"
    latest = max(memory.versions.values(), key=lambda row: row.version)
    assert latest.version > 1
    assert latest.body["status"] == "draft"
    assert latest.body["published"] is None
    assert latest.body["published_version"] is None
    assert latest.body["native_synthesis"]["private_marker"] == "keep-across-versions"


def test_only_publishing_uses_up_a_version(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    teacher_bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    memory.topic.stage = "summary"
    memory.instructor_id = teacher.id
    memory.draft = SimpleNamespace(
        id=uuid4(),
        topic_id=memory.topic.id,
        version=1,
        body={
            "status": "draft",
            "overview": "The first draft.",
            "viewpoint_summary": "Most kept the claim.",
            "denominator": 2,
            "groups": [],
            "ungrouped_report_ids": [],
        },
    )
    _install(monkeypatch, course_route_db, memory)
    url = f"/api/v1/topics/{memory.topic.id}/summary"
    headers = {"Authorization": teacher_bearer}

    def text(overview: str) -> dict:
        return {"overview": overview, "viewpoint_summary": "Most kept the claim."}

    def edit(overview: str) -> dict:
        response = auth_client.patch(url, headers=headers, json=text(overview))
        assert response.status_code == 200
        return response.json()["summary"]

    def review(overview: str) -> dict:
        response = auth_client.post(
            url + "/review", headers=headers, json=text(overview)
        )
        assert response.status_code == 200
        return response.json()

    def publish():
        return auth_client.post(url + "/publish", headers=headers)

    def read(**params) -> dict:
        response = auth_client.get(url, headers=headers, params=params)
        assert response.status_code == 200
        return response.json()

    # Every change to an unpublished draft replaces it.
    assert edit("The second draft.")["version"] == 1
    assert review("The second draft.") == {
        "version": 1,
        "summary_status": "reviewed",
        "message": "Summary reviewed",
    }
    assert edit("Not reviewed yet.")["version"] == 1
    blocked = publish()
    assert blocked.status_code == 400
    assert blocked.json()["detail"] == {
        "version": 1,
        "summary_status": "draft",
        "message": "Summary is not reviewed",
    }
    assert review("The first release.")["version"] == 1
    assert read()["published_versions"] == []
    assert publish().json()["version"] == 1

    # Saving the same text keeps the published version published.
    assert edit("The first release.")["summary_status"] == "published"
    assert read()["summary"]["version"] == 1

    # A published version is never changed; the next edit starts a new draft.
    assert edit("Draft after publishing.")["version"] == 2
    assert edit("Another draft.")["version"] == 2
    body = read()
    assert body["published_version"] == 1
    assert body["published_versions"] == [1]
    assert read(version=1)["summary"]["overview"] == "The first release."

    assert review("The second release.")["version"] == 2
    assert publish().json()["version"] == 2
    assert read()["published_versions"] == [2, 1]
    assert read(version=1)["summary"]["summary_status"] == "withdrawn"
    assert (
        auth_client.get(url, headers=headers, params={"version": 9}).status_code == 404
    )

    # Publishing the same content again after a withdrawal is the same version.
    assert auth_client.post(url + "/withdraw", headers=headers).status_code == 200
    assert read()["published_versions"] == [2, 1]
    assert review("The second release.")["version"] == 2
    assert publish().json()["version"] == 2
    assert auth_client.post(url + "/withdraw", headers=headers).status_code == 200
    assert edit("The second release.")["version"] == 2
    assert edit("Changed after withdrawing.")["version"] == 3
    assert read(version=2)["summary"]["overview"] == "The second release."
    assert read()["published_versions"] == [2, 1]


def test_rows_stored_before_the_rule_keep_their_numbers(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Version 1 is published; 2 to 4 are drafts the old rule numbered."""
    teacher_bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    memory.topic.stage = "summary"
    memory.instructor_id = teacher.id
    public = {"overview": "Version 1"}
    for version in range(1, 5):
        memory.versions[version] = SimpleNamespace(
            id=uuid4(),
            topic_id=memory.topic.id,
            version=version,
            body={
                "status": "published" if version == 1 else "draft",
                "overview": f"Version {version}",
                "viewpoint_summary": "Text",
                "denominator": 0,
                "groups": [],
                "ungrouped_report_ids": [],
                "published": public,
                "published_version": 1,
            },
        )
    _install(monkeypatch, course_route_db, memory)
    url = f"/api/v1/topics/{memory.topic.id}/summary"
    headers = {"Authorization": teacher_bearer}
    payload = {"overview": "Ready", "viewpoint_summary": "Text"}

    before = auth_client.get(url, headers=headers).json()
    reviewed = auth_client.post(url + "/review", headers=headers, json=payload)
    published = auth_client.post(url + "/publish", headers=headers)
    after = auth_client.get(url, headers=headers).json()

    assert before["published_versions"] == [1]
    assert reviewed.json()["version"] == 4
    assert published.json()["version"] == 4
    assert after["published_versions"] == [4, 1]


def _stored(memory: _Memory, version: int, status: str, live: int | None) -> None:
    memory.versions[version] = SimpleNamespace(
        id=uuid4(),
        topic_id=memory.topic.id,
        version=version,
        body={
            "status": status,
            "overview": f"Version {version}",
            "viewpoint_summary": "Text",
            "denominator": 0,
            "groups": [],
            "ungrouped_report_ids": [],
            "published": {"overview": f"Version {live}"} if live else None,
            "published_version": live,
        },
    )


@pytest.mark.parametrize("drafts", [(), (2,), (2, 3, 4)])
def test_discarding_goes_back_to_the_published_version(
    auth_client, store, course_route_db, monkeypatch, drafts
) -> None:
    teacher_bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    outsider_bearer, _ = _login(auth_client, store, "teacher2", UserRole.TEACHER)
    memory = _Memory()
    memory.topic.stage = "summary"
    memory.instructor_id = teacher.id
    _stored(memory, 1, "published", 1)
    for version in drafts:
        _stored(memory, version, "draft", 1)
    _install(monkeypatch, course_route_db, memory)
    url = f"/api/v1/topics/{memory.topic.id}/summary/draft"

    denied = auth_client.delete(url, headers={"Authorization": outsider_bearer})
    assert denied.status_code == 403
    assert len(memory.versions) == 1 + len(drafts)
    discarded = auth_client.delete(url, headers={"Authorization": teacher_bearer})

    assert discarded.status_code == 200
    assert list(memory.versions) == [1]
    body = discarded.json()
    assert body["published_version"] == 1
    assert body["published_versions"] == [1]
    assert body["summary"]["summary_status"] == "published"


def test_discarding_needs_a_published_version_and_no_running_job(
    auth_client, store, course_route_db, monkeypatch
) -> None:
    teacher_bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    memory.topic.stage = "summary"
    memory.instructor_id = teacher.id
    # Version 1 was withdrawn while version 2 was the draft.
    _stored(memory, 1, "withdrawn", 1)
    _stored(memory, 2, "draft", None)
    _install(monkeypatch, course_route_db, memory)
    url = f"/api/v1/topics/{memory.topic.id}/summary/draft"
    headers = {"Authorization": teacher_bearer}

    unpublished = auth_client.delete(url, headers=headers)
    assert unpublished.status_code == 409
    assert unpublished.json()["detail"] == "No published summary"

    _stored(memory, 2, "draft", 1)
    memory.summary_attempts.append(
        SimpleNamespace(
            topic_id=memory.topic.id,
            status="processing",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )
    )
    running = auth_client.delete(url, headers=headers)
    assert running.status_code == 409
    assert running.json()["detail"] == "A new draft is being generated"
    assert set(memory.versions) == {1, 2}


def test_privacy_and_result_routes_are_gone(auth_client: TestClient) -> None:
    session_id = uuid4()
    privacy = auth_client.patch(
        f"/api/v1/student/sessions/{session_id}/privacy",
        json={"is_anonymous": True},
    )
    result = auth_client.get(f"/api/v1/student/sessions/{session_id}/result")

    assert privacy.status_code == 404
    assert result.status_code == 404


def test_teacher_closure_count_and_confirmation_api(auth_client, store, monkeypatch):
    from fastapi import HTTPException

    from app.services import conversation_closure

    teacher_bearer, _ = _login(auth_client, store, "closure-teacher", UserRole.TEACHER)
    student_bearer, _ = _login(auth_client, store, "closure-student", UserRole.USER)
    topic_id = uuid4()
    status = {
        "topic_id": topic_id,
        "topic_status": "conversation",
        "open_dialogue_count": 2,
        "stage2_closed": False,
        "confirmation_required": True,
        "preparation_status": None,
    }
    read = AsyncMock(return_value=status)
    close = AsyncMock(
        side_effect=HTTPException(
            409,
            {"code": "open_dialogues_confirmation_required", "open_dialogue_count": 2},
        )
    )
    monkeypatch.setattr(conversation_closure, "read_status", read)
    monkeypatch.setattr(conversation_closure, "close", close)
    headers = {"Authorization": teacher_bearer}
    url = f"/api/v1/topics/{topic_id}"
    response = auth_client.get(url + "/conversation-status", headers=headers)
    assert response.status_code == 200 and response.json()["open_dialogue_count"] == 2
    close.assert_not_awaited()
    blocked = auth_client.post(url + "/end-conversation", headers=headers, json={})
    assert (
        blocked.status_code == 409
        and blocked.json()["detail"]["open_dialogue_count"] == 2
    )
    close.side_effect = None
    close.return_value = {
        **status,
        "topic_status": "summary",
        "open_dialogue_count": 0,
        "stage2_closed": True,
        "confirmation_required": False,
        "ended_dialogue_count": 2,
        "preparation_status": "pending",
    }
    ended = auth_client.post(
        url + "/end-conversation",
        headers=headers,
        json={"confirm_open_dialogues": True},
    )
    assert ended.status_code == 200 and ended.json()["preparation_status"] == "pending"
    assert close.await_args.kwargs["confirm"] is True
    denied = auth_client.post(
        url + "/end-conversation",
        headers={"Authorization": student_bearer},
        json={"confirm_open_dialogues": True},
    )
    assert denied.status_code == 403
    assert close.await_count == 2


def test_summary_text_length_limits(auth_client, store, course_route_db) -> None:
    from app.api.v1.routes.summaries import SummaryTextRequest

    payload = {"overview": "x" * 8000, "viewpoint_summary": "y" * 8000}
    assert SummaryTextRequest(**payload).model_dump(exclude_none=True) == payload
    bearer, _ = _login(auth_client, store, "summary-length", UserRole.TEACHER)
    headers = {"Authorization": bearer}
    url = f"/api/v1/topics/{uuid4()}/summary"
    for field in ("overview", "viewpoint_summary"):
        too_long = {**payload, field: "z" * 8001}
        assert auth_client.patch(url, headers=headers, json=too_long).status_code == 422
        assert (
            auth_client.post(
                url + "/review", headers=headers, json=too_long
            ).status_code
            == 422
        )
