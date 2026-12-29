"""Personal and teaching report API tests. Model preparation is never started."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.enums import UserRole
from app.crud import course as course_crud
from app.crud import report as report_crud
from app.crud import teacher_api_keys
from app.models.session import Session
from app.models.topic import Topic
from app.services import report_runner
from tests.api.v1.conftest import FakeStore, bearer_from, seed_user

READY = {
    "viewpoint_summary": "kept the earlier claim",
    "final_viewpoint": "the second account is narrower",
    "viewpoint_status": "revised",
    "evidence_status": "partial",
}


def test_student_get_and_post_use_preferred_language_without_regenerating(
    auth_client, store, course_route_db, monkeypatch
):
    from app.services import report_translation

    bearer, student = _login(auth_client, store, "report-language", UserRole.USER)
    memory = _Memory()
    memory.session.user_id = student.id
    memory.add_attempt("ready", dict(READY))
    _install(monkeypatch, course_route_db, memory)
    translate = AsyncMock(return_value={**READY, "viewpoint_summary": "English report"})
    monkeypatch.setattr(report_translation, "translated_report", translate)
    headers = {"Authorization": bearer}
    for language in ("en", "es"):
        preference = auth_client.patch(
            "/api/v1/users/me/preferences",
            headers=headers,
            json={"preferred_language": language},
        )
        assert preference.status_code == 200
        for method in (auth_client.get, auth_client.post):
            response = method(
                f"/api/v1/sessions/{memory.session.id}/report", headers=headers
            )
            assert response.status_code == 200
            assert translate.call_args.args[-1] == language
            assert response.json()["report"]["viewpoint_summary"] == "English report"
    assert not memory.reports_scheduled
    assert len(memory.attempts) == 1
    assert memory.attempts[0].result_json == READY


def _login(client: TestClient, store: FakeStore, account: str, role: UserRole):
    user = seed_user(store, account_id=account, role=role, name="Ada")
    response = client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": "password1"},
    )
    assert response.status_code == 200
    return bearer_from(response), user


def test_teacher_selected_report_uses_teacher_language_and_cached_opening(
    auth_client, store, course_route_db, monkeypatch
):
    from copy import deepcopy

    from app.services import opening_translation, report_translation

    bearer, teacher = _login(auth_client, store, "viewing-teacher", UserRole.TEACHER)
    memory = _Memory()
    memory.instructor_id = teacher.id
    memory.topic.opening_message = "Original opening"
    original = {
        **READY,
        "timeline": [
            {
                "turn": 1,
                "question": "Original opening",
                "evidence": "學生原話",
                "viewpoint_before": "",
                "viewpoint_after": "",
                "change_type": "",
                "attribution": "none",
            }
        ],
    }
    memory.add_attempt("ready", deepcopy(original))
    _install(monkeypatch, course_route_db, memory)
    translate = AsyncMock(
        return_value={
            **deepcopy(original),
            "viewpoint_summary": "Translated explanation",
        }
    )
    opening = AsyncMock(return_value="Translated opening")
    monkeypatch.setattr(report_translation, "translated_report", translate)
    monkeypatch.setattr(opening_translation, "translated_opening", opening)
    headers = {"Authorization": bearer}
    path = f"/api/v1/topics/{memory.topic.id}/reports"
    for language in ("en", "es"):
        assert (
            auth_client.patch(
                "/api/v1/users/me/preferences",
                headers=headers,
                json={"preferred_language": language},
            ).status_code
            == 200
        )
        response = auth_client.get(
            path, params={"session_id": str(memory.session.id)}, headers=headers
        )
        assert response.status_code == 200
        body = response.json()["reports"][0]["report"]
        assert body["viewpoint_summary"] == "Translated explanation"
        assert body["timeline"][0]["question"] == "Translated opening"
        assert body["timeline"][0]["evidence"] == "學生原話"
        assert translate.call_args.args[-1] == language
        assert opening.call_args.args[-1] == language
        assert memory.attempts[0].result_json == original
    translate.reset_mock()
    opening.reset_mock()
    # Opening the class table alone must not translate every student's report.
    assert auth_client.get(path, headers=headers).status_code == 200
    translate.assert_not_awaited()
    opening.assert_not_awaited()
    assert not memory.reports_scheduled


def test_teacher_report_detail_checks_instructor_and_topic_before_translation(
    auth_client, store, course_route_db, monkeypatch
):
    from app.services import report_translation

    bearer, teacher = _login(auth_client, store, "report-instructor", UserRole.TEACHER)
    outsider_bearer, _ = _login(auth_client, store, "other-teacher", UserRole.TEACHER)
    student_bearer, _ = _login(auth_client, store, "other-student", UserRole.USER)
    memory = _Memory()
    memory.instructor_id = teacher.id
    memory.add_attempt("ready", dict(READY))
    _install(monkeypatch, course_route_db, memory)
    translate = AsyncMock()
    monkeypatch.setattr(report_translation, "translated_report", translate)
    path = f"/api/v1/topics/{memory.topic.id}/reports"
    for token in (outsider_bearer, student_bearer):
        response = auth_client.get(
            path,
            params={"session_id": str(memory.session.id)},
            headers={"Authorization": token},
        )
        assert response.status_code == 403
    response = auth_client.get(
        path, params={"session_id": str(uuid4())}, headers={"Authorization": bearer}
    )
    assert response.status_code == 404
    translate.assert_not_awaited()


def test_student_and_teacher_original_fallback_never_calls_translation(
    auth_client, store, course_route_db, monkeypatch
):
    from app.services import opening_translation, report_translation

    student_token, student = _login(auth_client, store, "original-owner", UserRole.USER)
    teacher_token, teacher = _login(
        auth_client, store, "original-instructor", UserRole.TEACHER
    )
    classmate_token, _ = _login(auth_client, store, "original-classmate", UserRole.USER)
    outsider_token, _ = _login(
        auth_client, store, "original-outsider", UserRole.TEACHER
    )
    memory = _Memory()
    memory.instructor_id = teacher.id
    memory.session.user_id = student.id
    memory.topic.opening_message = "原始開場"
    original = {
        **READY,
        "viewpoint_summary": "原始報告",
        "timeline": [
            {
                "turn": 1,
                "question": "原始開場",
                "evidence": "學生原話",
                "viewpoint_before": "",
                "viewpoint_after": "",
                "change_type": "",
                "attribution": "none",
            }
        ],
    }
    memory.add_attempt("ready", original)
    _install(monkeypatch, course_route_db, memory)
    report_translation_call = AsyncMock(
        side_effect=AssertionError("Original must not translate")
    )
    opening_call = AsyncMock(side_effect=AssertionError("Original must not translate"))
    monkeypatch.setattr(
        report_translation, "translated_report", report_translation_call
    )
    monkeypatch.setattr(opening_translation, "translated_opening", opening_call)
    for token in (student_token, teacher_token):
        assert (
            auth_client.patch(
                "/api/v1/users/me/preferences",
                headers={"Authorization": token},
                json={"preferred_language": "en"},
            ).status_code
            == 200
        )
    student_path = f"/api/v1/sessions/{memory.session.id}/report"
    teacher_path = f"/api/v1/topics/{memory.topic.id}/reports"
    response = auth_client.get(
        student_path,
        params={"original": True},
        headers={"Authorization": student_token},
    )
    assert response.status_code == 200
    assert response.json()["report"]["viewpoint_summary"] == "原始報告"
    response = auth_client.get(
        teacher_path,
        params={"original": True, "session_id": str(memory.session.id)},
        headers={"Authorization": teacher_token},
    )
    assert response.status_code == 200
    assert (
        response.json()["reports"][0]["report"]["timeline"][0]["question"] == "原始開場"
    )
    assert (
        auth_client.get(
            student_path,
            params={"original": True},
            headers={"Authorization": classmate_token},
        ).status_code
        == 404
    )
    assert (
        auth_client.get(
            teacher_path,
            params={"original": True, "session_id": str(memory.session.id)},
            headers={"Authorization": outsider_token},
        ).status_code
        == 403
    )
    assert student.languages[0].language.code == "en"
    assert teacher.languages[0].language.code == "en"
    report_translation_call.assert_not_awaited()
    opening_call.assert_not_awaited()
    assert not memory.reports_scheduled


class _Memory:
    def __init__(self) -> None:
        self.topic = SimpleNamespace(
            id=uuid4(), course_id=uuid4(), stage="conversation"
        )
        self.session = SimpleNamespace(
            id=uuid4(),
            user_id=None,
            topic_id=self.topic.id,
            outcome="completed",
            generation_meta=None,
            completed_at=None,
            goal_reached=True,
            ended_at=None,
            ending_reason=None,
        )
        self.attempts: list[SimpleNamespace] = []
        self.reports_scheduled: list = []
        self.instructor_id = None

    def add_attempt(self, status: str, body: dict | None) -> SimpleNamespace:
        row = SimpleNamespace(
            id=uuid4(),
            session_id=self.session.id,
            status=status,
            result_json=body,
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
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

    async def owned(_db, *, session_id, user_id):
        if session_id != memory.session.id or user_id != memory.session.user_id:
            return None
        return memory.session

    async def list_for_session(_db, session_id):
        return [row for row in memory.attempts if row.session_id == session_id]

    async def list_for_sessions(_db, session_ids):
        return [row for row in memory.attempts if row.session_id in session_ids]

    async def insert_pending(_db, session_id, progress=None):
        return memory.add_attempt("pending", None)

    async def is_instructor(_db, *, course_id, teacher_id):
        return (
            course_id == memory.topic.course_id and teacher_id == memory.instructor_id
        )

    async def topic_dialogues(_db, topic_id):
        assert topic_id == memory.topic.id
        return [(memory.session, "Ada")]

    monkeypatch.setattr(report_crud, "owned_session", owned)
    monkeypatch.setattr(report_crud, "list_for_session", list_for_session)
    monkeypatch.setattr(report_crud, "list_for_sessions", list_for_sessions)
    monkeypatch.setattr(report_crud, "insert_pending", insert_pending)
    monkeypatch.setattr(report_crud, "student_turn_count", AsyncMock(return_value=2))
    monkeypatch.setattr(report_crud, "topic_dialogues", topic_dialogues)
    monkeypatch.setattr(report_crud, "class_size", AsyncMock(return_value=4))
    monkeypatch.setattr(course_crud, "is_course_instructor", is_instructor)
    monkeypatch.setattr(
        report_runner,
        "schedule",
        lambda attempt_id: memory.reports_scheduled.append(attempt_id),
    )


def test_student_read_hides_the_name_and_teaching_read_shows_it(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    student_bearer, student = _login(auth_client, store, "student1", UserRole.USER)
    teacher_bearer, teacher = _login(auth_client, store, "teacher1", UserRole.TEACHER)
    memory = _Memory()
    memory.session.user_id = student.id
    memory.instructor_id = teacher.id
    memory.add_attempt("ready", dict(READY))
    _install(monkeypatch, course_route_db, memory)

    student_read = auth_client.get(
        f"/api/v1/sessions/{memory.session.id}/report",
        headers={"Authorization": student_bearer},
    )
    teaching_read = auth_client.get(
        f"/api/v1/topics/{memory.topic.id}/reports",
        headers={"Authorization": teacher_bearer},
    )

    assert student_read.status_code == 200
    assert "student_display_name" not in student_read.text
    assert (
        student_read.json()["report"]["viewpoint_summary"] == READY["viewpoint_summary"]
    )
    assert teaching_read.status_code == 200
    assert teaching_read.json()["reports"][0]["student_display_name"] == "Ada"
    assert teaching_read.json()["ready_count"] == 1


def test_uncompleted_dialogue_and_classmate_have_no_report(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_bearer, owner = _login(auth_client, store, "owner", UserRole.USER)
    classmate_bearer, _ = _login(auth_client, store, "classmate", UserRole.USER)
    memory = _Memory()
    memory.session.user_id = owner.id
    memory.session.outcome = "open"
    _install(monkeypatch, course_route_db, memory)

    rejected = auth_client.post(
        f"/api/v1/sessions/{memory.session.id}/report",
        headers={"Authorization": owner_bearer},
    )
    missing = auth_client.get(
        f"/api/v1/sessions/{memory.session.id}/report",
        headers={"Authorization": classmate_bearer},
    )

    assert rejected.status_code == 409
    assert rejected.json()["detail"] == "Dialogue is not report-eligible"
    assert missing.status_code == 404
    assert memory.reports_scheduled == []


def test_failed_retry_keeps_the_ready_body(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, student = _login(auth_client, store, "student1", UserRole.USER)
    memory = _Memory()
    memory.session.user_id = student.id
    ready = memory.add_attempt("ready", dict(READY))
    memory.add_attempt("failed", None)
    _install(monkeypatch, course_route_db, memory)

    started = auth_client.post(
        f"/api/v1/sessions/{memory.session.id}/report",
        headers={"Authorization": bearer},
    )
    reread = auth_client.get(
        f"/api/v1/sessions/{memory.session.id}/report",
        headers={"Authorization": bearer},
    )

    assert started.status_code == 200
    assert started.json()["report_status"] == "pending"
    assert started.json()["report"]["viewpoint_summary"] == READY["viewpoint_summary"]
    assert memory.reports_scheduled
    assert memory.attempts[0].id == ready.id
    assert memory.attempts[0].status == "ready"
    assert reread.json()["report"]["report_id"] == str(ready.id)
    assert memory.session.outcome == "completed"


@pytest.mark.parametrize("keys", [[], [SimpleNamespace(id=1)]], ids=["none", "saved"])
def test_a_failed_report_says_whether_the_teacher_key_is_missing(
    auth_client, store, course_route_db, monkeypatch, keys
):
    bearer, student = _login(auth_client, store, "student1", UserRole.USER)
    memory = _Memory()
    memory.session.user_id = student.id
    memory.add_attempt("failed", None)
    _install(monkeypatch, course_route_db, memory)
    owner = uuid4()
    monkeypatch.setattr(
        course_crud,
        "get_course_by_id",
        AsyncMock(return_value=SimpleNamespace(created_by=owner)),
    )
    listed = AsyncMock(return_value=keys)
    monkeypatch.setattr(teacher_api_keys, "list_keys", listed)

    response = auth_client.get(
        f"/api/v1/sessions/{memory.session.id}/report",
        headers={"Authorization": bearer},
    )

    assert response.json() == {
        "report_status": "failed",
        "report": None,
        "teacher_key_missing": not keys,
    }
    listed.assert_awaited_once_with(course_route_db, owner)
