"""Admin console API tests (fake store; no PostgreSQL)."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.enums import AiUsageStage, UserRole
from app.core.security import verify_password
from app.core.yaml_config import yaml_config
from app.crud import admin_console as admin_crud
from app.services import admin_console as admin_console_service
from tests.api.v1.conftest import FakeStore, bearer_from, seed_user


@pytest.fixture
def elevated_client(
    auth_client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["admin"])

    def _row(u) -> admin_crud.UserRow:
        return admin_crud.UserRow(
            id=u.id,
            account_id=u.account_id,
            name=u.name,
            role=u.role,
            must_change_password=u.password.must_change_password,
            course_count=0,
            created_at=u.created_at,
        )

    async def fake_list_users(_db, *, category, super_admin_accounts, q, offset, limit):
        def category_of(u) -> str:
            return "ADMIN" if u.account_id in super_admin_accounts else u.role

        matching = [
            u
            for u in store.users_by_id.values()
            if not q or q in u.account_id or q in u.name
        ]
        counts = dict.fromkeys(admin_crud.ACCOUNT_CATEGORIES, 0)
        for u in matching:
            counts[category_of(u)] += 1
        selected = [u for u in matching if category_of(u) == category]
        return (
            [_row(u) for u in selected[offset : offset + limit]],
            len(selected),
            counts,
        )

    async def fake_get_user(_db, user_id):
        u = store.users_by_id.get(user_id)
        return None if u is None else _row(u)

    async def fake_update_user_name(_db, user_id, name):
        u = store.users_by_id.get(user_id)
        if u is None:
            return None
        u.name = name
        return _row(u)

    async def fake_list_user_courses(_db, _user_id):
        return []

    async def fake_get_course(_db, _course_id):
        return None

    teacher_a, teacher_b = uuid.uuid4(), uuid.uuid4()
    ai_calls: dict[str, dict] = {}

    async def fake_list_ai_teacher_usage(_db, **kwargs):
        ai_calls["teachers"] = kwargs
        return [
            admin_crud.AiTeacherUsageRow(
                teacher_id=teacher_a,
                account_id="ta",
                name="Teacher A",
                api_key_configured=True,
                request_count=5,
                total_tokens=400,
                server_cost_usd=Decimal("0.50"),
                failed_count=1,
                completed_count=4,
                last_used_at=datetime(2026, 12, 3, tzinfo=UTC),
            ),
            admin_crud.AiTeacherUsageRow(
                teacher_id=teacher_b,
                account_id="tb",
                name="Teacher B",
                api_key_configured=False,
                request_count=0,
                total_tokens=0,
                server_cost_usd=Decimal(0),
                failed_count=0,
                completed_count=0,
                last_used_at=None,
            ),
        ]

    async def fake_list_ai_events(_db, **kwargs):
        ai_calls["events"] = kwargs
        row = admin_crud.AiEventRow(
            id=uuid.uuid4(),
            started_at=datetime(2026, 12, 3, tzinfo=UTC),
            teacher_id=teacher_a,
            teacher_account_id="ta",
            teacher_name="Teacher A",
            course_id=uuid.uuid4(),
            course_name="Physics",
            topic_id=uuid.uuid4(),
            topic_title="Who decides",
            session_id=uuid.uuid4(),
            stage=AiUsageStage.DIALOGUE.value,
            task="dialogue_status",
            model_id="openai/gpt-5-mini",
            credential_source="server",
            status="failed",
            error_reason="http_429",
            http_status=429,
            latency_ms=120,
            total_tokens=None,
            cost_usd=None,
            has_payload=True,
        )
        own_key = dataclasses.replace(
            row,
            id=uuid.uuid4(),
            credential_source="teacher",
            status="success",
            error_reason=None,
            http_status=200,
            total_tokens=900,
            cost_usd=Decimal("0.3"),
        )
        system_key = dataclasses.replace(
            own_key, id=uuid.uuid4(), credential_source="server"
        )
        stats = admin_crud.AiEventStats(
            request_count=3,
            teacher_tokens=900,
            server_tokens=None,
            server_cost_usd=Decimal("0.2"),
            failed_count=1,
            completed_count=2,
        )
        return [row, own_key, system_key], stats

    async def fake_get_people(_db, ids):
        names = {teacher_a: ("ta", "Teacher A"), teacher_b: ("tb", "Teacher B")}
        return {
            i: admin_crud.PersonRow(id=i, account_id=names[i][0], name=names[i][1])
            for i in ids
        }

    monkeypatch.setattr("app.crud.admin_console.get_people", fake_get_people)
    monkeypatch.setattr("app.crud.admin_console.list_users", fake_list_users)
    monkeypatch.setattr("app.crud.admin_console.get_user", fake_get_user)
    monkeypatch.setattr(
        "app.crud.admin_console.update_user_name", fake_update_user_name
    )
    monkeypatch.setattr(
        "app.crud.admin_console.list_user_courses", fake_list_user_courses
    )
    monkeypatch.setattr("app.crud.admin_console.get_course", fake_get_course)
    monkeypatch.setattr(
        "app.crud.admin_console.list_ai_teacher_usage", fake_list_ai_teacher_usage
    )
    monkeypatch.setattr("app.crud.admin_console.list_ai_events", fake_list_ai_events)
    auth_client.ai_calls = ai_calls

    # Courses and memberships for delete / remove-member (records every call).
    courses: dict[uuid.UUID, SimpleNamespace] = {}
    memberships: dict[tuple[uuid.UUID, uuid.UUID], SimpleNamespace] = {}
    calls: list[tuple] = []
    auth_client.courses = courses
    auth_client.memberships = memberships
    auth_client.course_calls = calls

    async def fake_get_course_by_id(_db, course_id):
        return courses.get(course_id)

    async def fake_delete_course(_db, course):
        calls.append(("delete_course", course.id))
        courses.pop(course.id, None)

    async def fake_get_active_membership(_db, *, course_id, user_id, for_update=False):
        m = memberships.get((course_id, user_id))
        return m if m is not None and m.left_at is None else None

    async def fake_soft_delete(_db, *, course_id, user_id):
        calls.append(("soft_delete", course_id, user_id))
        memberships[(course_id, user_id)].left_at = datetime.now(UTC)
        return True

    async def fake_remove_ta(_db, membership):
        calls.append(("remove_ta", membership.course_id, membership.user_id))
        membership.role = "STUDENT"
        membership.left_at = datetime.now(UTC)

    monkeypatch.setattr("app.crud.course.get_course_by_id", fake_get_course_by_id)
    monkeypatch.setattr("app.crud.course.delete_course", fake_delete_course)
    monkeypatch.setattr(
        "app.crud.course.get_active_membership", fake_get_active_membership
    )
    monkeypatch.setattr(
        "app.crud.course.soft_delete_student_membership_by_ids", fake_soft_delete
    )
    monkeypatch.setattr("app.crud.course.remove_ta_from_course", fake_remove_ta)
    return auth_client


def _login(client: TestClient, account: str, password: str = "password1") -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": password},
    )
    assert response.status_code == 200
    return bearer_from(response)


def _admin_headers(client: TestClient, store: FakeStore) -> dict[str, str]:
    seed_user(store, account_id="admin", name="Admin")
    return {"Authorization": _login(client, "admin")}


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/admin/ai/teachers"),
        ("get", "/api/v1/admin/ai/events"),
        ("get", "/api/v1/admin/users"),
        ("get", f"/api/v1/admin/users/{uuid.uuid4()}"),
        ("patch", f"/api/v1/admin/users/{uuid.uuid4()}"),
        ("post", f"/api/v1/admin/users/{uuid.uuid4()}/reset-password"),
        ("get", "/api/v1/admin/courses"),
        ("get", f"/api/v1/admin/courses/{uuid.uuid4()}"),
        ("post", "/api/v1/admin/users"),
        ("delete", f"/api/v1/admin/users/{uuid.uuid4()}"),
        ("delete", f"/api/v1/admin/courses/{uuid.uuid4()}"),
        ("delete", f"/api/v1/admin/courses/{uuid.uuid4()}/members/{uuid.uuid4()}"),
        ("get", f"/api/v1/admin/ai/events/{uuid.uuid4()}"),
        ("get", f"/api/v1/admin/sessions/{uuid.uuid4()}"),
    ],
)
def test_non_admin_forbidden(
    elevated_client: TestClient, store: FakeStore, method: str, path: str
) -> None:
    seed_user(store, account_id="teach1", role=UserRole.TEACHER)
    headers = {"Authorization": _login(elevated_client, "teach1")}
    kwargs = (
        {"json": {"name": "x", "account_id": "x", "role": "USER"}}
        if method in ("patch", "post") and not path.endswith("reset-password")
        else {}
    )
    response = getattr(elevated_client, method)(path, headers=headers, **kwargs)
    assert response.status_code == 403


def test_unauthenticated(elevated_client: TestClient) -> None:
    assert elevated_client.get("/api/v1/admin/users").status_code == 401


def test_list_users_splits_tabs_and_counts(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    seed_user(store, account_id="stu1", name="Student One")
    seed_user(store, account_id="stu2", name="Student Two")
    seed_user(store, account_id="teach1", role=UserRole.TEACHER)

    # Default tab is students; the admin (a USER row) is not listed there.
    students = elevated_client.get("/api/v1/admin/users", headers=headers).json()
    assert sorted(i["account_id"] for i in students["items"]) == ["stu1", "stu2"]
    assert students["total"] == 2
    assert students["counts"] == {"USER": 2, "TEACHER": 1, "ADMIN": 1}

    admins = elevated_client.get(
        "/api/v1/admin/users", params={"role": "ADMIN"}, headers=headers
    ).json()
    assert [i["account_id"] for i in admins["items"]] == ["admin"]
    assert admins["items"][0]["is_super_admin"] is True

    searched = elevated_client.get(
        "/api/v1/admin/users", params={"q": "Two"}, headers=headers
    ).json()
    assert [i["account_id"] for i in searched["items"]] == ["stu2"]
    assert searched["counts"] == {"USER": 1, "TEACHER": 0, "ADMIN": 0}


def test_list_users_rejects_bad_params(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    for params in ({"page": 0}, {"page_size": 101}, {"role": "SUPERADMIN"}):
        response = elevated_client.get(
            "/api/v1/admin/users", params=params, headers=headers
        )
        assert response.status_code == 422


def test_user_detail_and_404(elevated_client: TestClient, store: FakeStore) -> None:
    headers = _admin_headers(elevated_client, store)
    student = seed_user(store, account_id="stu1")

    detail = elevated_client.get(
        f"/api/v1/admin/users/{student.id}", headers=headers
    ).json()
    assert detail["account_id"] == "stu1"
    assert detail["courses"] == []

    missing = elevated_client.get(
        f"/api/v1/admin/users/{uuid.uuid4()}", headers=headers
    )
    assert missing.status_code == 404


def test_rename_user(elevated_client: TestClient, store: FakeStore) -> None:
    headers = _admin_headers(elevated_client, store)
    teacher = seed_user(store, account_id="teach1", role=UserRole.TEACHER)

    response = elevated_client.patch(
        f"/api/v1/admin/users/{teacher.id}",
        json={"name": "  林老師  "},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["name"] == "林老師"
    assert teacher.name == "林老師"


def test_rename_validation_admin_and_missing(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    student = seed_user(store, account_id="stu1")
    admin = store.users_by_account["admin"]

    for name in ("   ", "x" * 129):
        blank = elevated_client.patch(
            f"/api/v1/admin/users/{student.id}", json={"name": name}, headers=headers
        )
        assert blank.status_code == 422

    forbidden = elevated_client.patch(
        f"/api/v1/admin/users/{admin.id}", json={"name": "New"}, headers=headers
    )
    assert forbidden.status_code == 403
    assert admin.name == "Admin"

    missing = elevated_client.patch(
        f"/api/v1/admin/users/{uuid.uuid4()}", json={"name": "New"}, headers=headers
    )
    assert missing.status_code == 404


def test_reset_student_password(elevated_client: TestClient, store: FakeStore) -> None:
    headers = _admin_headers(elevated_client, store)
    student = seed_user(store, account_id="stu1")

    response = elevated_client.post(
        f"/api/v1/admin/users/{student.id}/reset-password", headers=headers
    )
    assert response.status_code == 200
    new_password = response.json()["password"]
    assert verify_password(new_password, student.password.password_hash)
    assert student.password.must_change_password is True


def test_reset_super_admin_forbidden_and_missing_404(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    admin = store.users_by_account["admin"]

    forbidden = elevated_client.post(
        f"/api/v1/admin/users/{admin.id}/reset-password", headers=headers
    )
    assert forbidden.status_code == 403

    missing = elevated_client.post(
        f"/api/v1/admin/users/{uuid.uuid4()}/reset-password", headers=headers
    )
    assert missing.status_code == 404


def test_reset_teacher_password_revokes_sessions_and_forces_change(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    teacher = seed_user(store, account_id="teach1", role=UserRole.TEACHER)
    _login(elevated_client, "teach1")
    assert teacher.id in store.refresh_by_raw.values()

    response = elevated_client.post(
        f"/api/v1/admin/users/{teacher.id}/reset-password", headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "Password reset"
    new_password = body["password"]
    assert teacher.password.must_change_password is True
    assert teacher.id not in store.refresh_by_raw.values()

    old_login = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "teach1", "password": "password1"},
    )
    assert old_login.status_code == 401
    new_login = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "teach1", "password": new_password},
    )
    assert new_login.status_code == 200
    assert new_login.json()["must_change_password"] is True


def test_reset_elevated_teacher_password_forbidden(
    elevated_client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = _admin_headers(elevated_client, store)
    elevated = seed_user(store, account_id="elevated-teacher", role=UserRole.TEACHER)
    original_hash = elevated.password.password_hash
    monkeypatch.setattr(
        yaml_config, "SUPER_ADMIN_ACCOUNTS", ["admin", "elevated-teacher"]
    )

    response = elevated_client.post(
        f"/api/v1/admin/users/{elevated.id}/reset-password", headers=headers
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Cannot reset elevated admin account password"
    assert elevated.password.password_hash == original_hash


def test_ai_teachers_lists_system_key_cost_and_failure_rate(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    response = elevated_client.get("/api/v1/admin/ai/teachers", headers=headers)
    assert response.status_code == 200
    first, second = response.json()
    assert first["teacher"]["account_id"] == "ta"
    assert (first["total_tokens"], first["server_cost_usd"]) == (400, 0.5)
    # What a teacher spends on their own key stays private to the teacher.
    assert "teacher_cost_usd" not in first
    assert first["failure_rate"] == 0.25
    assert first["last_used_at"].startswith("2026-12-03")
    # A teacher without an API key and without calls is still listed.
    assert second["api_key_configured"] is False
    assert second["request_count"] == 0
    assert second["failure_rate"] is None
    assert second["last_used_at"] is None
    # No dates means all time.
    calls = elevated_client.ai_calls["teachers"]
    assert calls == {"start": None, "end": None}


def test_ai_dates_are_inclusive_taipei_days(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    response = elevated_client.get(
        "/api/v1/admin/ai/teachers?start=2026-12-01&end=2026-12-04", headers=headers
    )
    assert response.status_code == 200
    calls = elevated_client.ai_calls["teachers"]
    assert calls["start"] == datetime(2026, 11, 30, 16, tzinfo=UTC)
    assert calls["end"] == datetime(2026, 12, 4, 16, tzinfo=UTC)


def test_ai_events_filters_page_and_stats(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    teacher_id = uuid.uuid4()
    course_id = uuid.uuid4()
    response = elevated_client.get(
        "/api/v1/admin/ai/events",
        params={
            "teacher_id": str(teacher_id),
            "course_id": str(course_id),
            "status": "failed",
            "stage": "dialogue",
            "page": 2,
            "page_size": 10,
        },
        headers=headers,
    )
    assert response.status_code == 200
    calls = elevated_client.ai_calls["events"]
    assert calls["teacher_id"] == teacher_id
    assert calls["course_id"] == course_id
    assert (calls["status"], calls["stage"]) == ("failed", "dialogue")
    assert (calls["offset"], calls["limit"]) == (10, 10)
    body = response.json()
    assert body["total"] == 3 and body["page"] == 2
    assert body["stats"] == {
        "request_count": 3,
        "teacher_tokens": 900,
        "server_tokens": None,
        "server_cost_usd": 0.2,
        "failed_count": 1,
        "failure_rate": 0.5,
    }
    item = body["items"][0]
    assert item["course"]["name"] == "Physics"
    assert item["teacher"]["account_id"] == "ta"
    assert (item["status"], item["error_reason"]) == ("failed", "http_429")
    assert item["credential_source"] == "server"
    assert item["topic"]["title"] == "Who decides"
    assert item["session_id"] and item["has_payload"] is True
    own_key, system_key = body["items"][1:]
    assert (own_key["total_tokens"], own_key["cost_usd"]) == (900, None)
    assert (system_key["total_tokens"], system_key["cost_usd"]) == (900, 0.3)


@pytest.mark.parametrize(
    "query",
    [
        "start=2026-12-05&end=2026-12-01",
        "status=pending",
        "stage=unknown",
        "start=not-a-date",
        "page_size=101",
    ],
)
def test_ai_events_rejects_invalid_filters(
    elevated_client: TestClient, store: FakeStore, query: str
) -> None:
    headers = _admin_headers(elevated_client, store)
    response = elevated_client.get(f"/api/v1/admin/ai/events?{query}", headers=headers)
    assert response.status_code == 422


def test_course_detail_404(elevated_client: TestClient, store: FakeStore) -> None:
    headers = _admin_headers(elevated_client, store)
    response = elevated_client.get(
        f"/api/v1/admin/courses/{uuid.uuid4()}", headers=headers
    )
    assert response.status_code == 404


def _course(client: TestClient) -> uuid.UUID:
    course_id = uuid.uuid4()
    client.courses[course_id] = SimpleNamespace(id=course_id)
    return course_id


def _member(
    client: TestClient, course_id: uuid.UUID, role: str = "STUDENT"
) -> uuid.UUID:
    user_id = uuid.uuid4()
    client.memberships[(course_id, user_id)] = SimpleNamespace(
        course_id=course_id, user_id=user_id, role=role, left_at=None
    )
    return user_id


def test_delete_course(elevated_client: TestClient, store: FakeStore) -> None:
    headers = _admin_headers(elevated_client, store)
    course_id = _course(elevated_client)
    response = elevated_client.delete(
        f"/api/v1/admin/courses/{course_id}", headers=headers
    )
    assert response.status_code == 204
    assert elevated_client.course_calls == [("delete_course", course_id)]

    again = elevated_client.delete(
        f"/api/v1/admin/courses/{course_id}", headers=headers
    )
    assert again.status_code == 404
    assert again.json()["detail"] == "Course not found"


def test_remove_student_is_soft_and_ta_is_revoked(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    course_id = _course(elevated_client)
    student_id = _member(elevated_client, course_id)
    ta_id = _member(elevated_client, course_id, role="TA")

    for user_id in (student_id, ta_id):
        response = elevated_client.delete(
            f"/api/v1/admin/courses/{course_id}/members/{user_id}", headers=headers
        )
        assert response.status_code == 204
    assert elevated_client.course_calls == [
        ("soft_delete", course_id, student_id),
        ("remove_ta", course_id, ta_id),
    ]

    # Already removed → 404, nothing else happens.
    again = elevated_client.delete(
        f"/api/v1/admin/courses/{course_id}/members/{student_id}", headers=headers
    )
    assert again.status_code == 404
    assert again.json()["detail"] == "Member not found"
    assert len(elevated_client.course_calls) == 2


def test_remove_member_unknown_course(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    response = elevated_client.delete(
        f"/api/v1/admin/courses/{uuid.uuid4()}/members/{uuid.uuid4()}",
        headers=headers,
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Course not found"


def _event_row(**overrides) -> admin_crud.AiEventRow:
    values = {
        "id": uuid.uuid4(),
        "started_at": datetime(2026, 12, 3, tzinfo=UTC),
        "teacher_id": uuid.uuid4(),
        "teacher_account_id": "ta",
        "teacher_name": "Teacher A",
        "course_id": uuid.uuid4(),
        "course_name": "Physics",
        "topic_id": uuid.uuid4(),
        "topic_title": "Who decides",
        "session_id": uuid.uuid4(),
        "stage": AiUsageStage.DIALOGUE.value,
        "task": "dialogue_reply",
        "model_id": "openai/gpt-6-luna",
        "credential_source": "server",
        "status": "success",
        "error_reason": None,
        "http_status": 200,
        "latency_ms": 700,
        "total_tokens": 900,
        "cost_usd": Decimal("0.3"),
        "has_payload": True,
    }
    return admin_crud.AiEventRow(**{**values, **overrides})


RESPONSE = (
    '{"id": "gen-1", "choices": [], "usage": {"total_tokens": 900, "cost": 0.3,'
    ' "cost_details": {"upstream_inference_cost": 0.3}}}'
)


def test_ai_events_filter_by_activity_and_conversation(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    topic_id, session_id = uuid.uuid4(), uuid.uuid4()
    response = elevated_client.get(
        "/api/v1/admin/ai/events",
        params={"topic_id": str(topic_id), "session_id": str(session_id)},
        headers=headers,
    )
    assert response.status_code == 200
    calls = elevated_client.ai_calls["events"]
    assert (calls["topic_id"], calls["session_id"]) == (topic_id, session_id)


@pytest.mark.parametrize("source", ["server", "teacher"])
def test_ai_event_detail_returns_the_raw_payload(
    elevated_client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
) -> None:
    headers = _admin_headers(elevated_client, store)
    row = _event_row(credential_source=source)
    payload = admin_crud.AiPayloadRow(
        request_json={"model": "m", "messages": [{"role": "user", "content": "hi"}]},
        response_text=RESPONSE,
        response_truncated=False,
    )

    async def fake_get_ai_event(_db, event_id):
        return (row, payload) if event_id == row.id else None

    monkeypatch.setattr("app.crud.admin_console.get_ai_event", fake_get_ai_event)
    response = elevated_client.get(f"/api/v1/admin/ai/events/{row.id}", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["request_json"]["messages"][0]["content"] == "hi"
    assert body["payload_expired"] is False and body["retention_days"] == 30
    assert body["topic"]["title"] == "Who decides"
    assert '"id": "gen-1"' in body["response_text"]
    if source == "server":
        assert (body["total_tokens"], body["cost_usd"]) == (900, 0.3)
        assert '"cost": 0.3' in body["response_text"]
    else:
        # What a teacher's own key cost stays private, also inside the raw
        # response; the tokens are shown.
        assert (body["total_tokens"], body["cost_usd"]) == (900, None)
        assert '"total_tokens": 900' in body["response_text"]
        assert "cost" not in body["response_text"]
        assert "0.3" not in body["response_text"]

    missing = elevated_client.get(
        f"/api/v1/admin/ai/events/{uuid.uuid4()}", headers=headers
    )
    assert missing.status_code == 404


def test_own_key_cost_is_blanked_in_text_that_is_not_json() -> None:
    # A response cut off at the size limit no longer parses as JSON.
    cut = '{"usage": {"total_tokens": 900, "cost": 0.3, "cost_details": {"upstream_inference_cost": "0.3"'
    text = admin_console_service._without_cost(cut)
    assert '"total_tokens": 900' in text
    assert "0.3" not in text


def test_ai_event_detail_after_retention(
    elevated_client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _admin_headers(elevated_client, store)
    row = _event_row(has_payload=False)

    async def fake_get_ai_event(_db, _event_id):
        return row, None

    monkeypatch.setattr("app.crud.admin_console.get_ai_event", fake_get_ai_event)
    body = elevated_client.get(
        f"/api/v1/admin/ai/events/{row.id}", headers=headers
    ).json()
    assert body["payload_expired"] is True
    assert (body["request_json"], body["response_text"]) == (None, None)


def test_session_detail_lists_messages_lookups_and_ai_calls(
    elevated_client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _admin_headers(elevated_client, store)
    session_id = uuid.uuid4()
    at = datetime(2026, 12, 3, tzinfo=UTC)
    session = admin_crud.SessionRow(
        id=session_id,
        student_id=uuid.uuid4(),
        student_account_id="s1",
        student_name="Student One",
        course_id=uuid.uuid4(),
        course_name="Physics",
        topic_id=uuid.uuid4(),
        topic_title="Who decides",
        status="COMPLETED",
        outcome="completed",
        goal_reached=True,
        ending_reason="goal_reached",
        started_at=at,
        completed_at=at,
        ended_at=at,
    )
    messages = [
        admin_crud.SessionMessageRow(uuid.uuid4(), "ai", "Why?", None, at),
        admin_crud.SessionMessageRow(uuid.uuid4(), "student", "Because.", None, at),
    ]
    lookups = [
        admin_crud.SessionMessageRow(uuid.uuid4(), "student", "What is X?", "Why?", at)
    ]
    events = [
        _event_row(session_id=session_id),
        _event_row(session_id=session_id, credential_source="teacher"),
    ]

    async def fake_get_session(_db, ident):
        return session if ident == session_id else None

    async def fake_messages(_db, _ident):
        return messages

    async def fake_lookups(_db, _ident):
        return lookups

    async def fake_events(_db, _ident):
        return events

    monkeypatch.setattr("app.crud.admin_console.get_session", fake_get_session)
    monkeypatch.setattr("app.crud.admin_console.list_session_messages", fake_messages)
    monkeypatch.setattr("app.crud.admin_console.list_session_lookups", fake_lookups)
    monkeypatch.setattr("app.crud.admin_console.list_session_ai_events", fake_events)

    response = elevated_client.get(
        f"/api/v1/admin/sessions/{session_id}", headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["student"]["account_id"] == "s1"
    assert body["topic"]["title"] == "Who decides"
    assert [m["content"] for m in body["messages"]] == ["Why?", "Because."]
    assert body["lookups"][0]["quote"] == "Why?"
    assert [e["cost_usd"] for e in body["ai_events"]] == [0.3, None]

    missing = elevated_client.get(
        f"/api/v1/admin/sessions/{uuid.uuid4()}", headers=headers
    )
    assert missing.status_code == 404
