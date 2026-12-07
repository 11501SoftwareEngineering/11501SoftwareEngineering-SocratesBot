"""Admin console API tests (fake store; no PostgreSQL)."""

from __future__ import annotations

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

    async def fake_list_ai_usage_events(_db, *, start, end):
        assert start.day == 1

        def event(teacher_id, *, tokens, cost, status, finished=True):
            return SimpleNamespace(
                teacher_id=teacher_id,
                stage=AiUsageStage.DIALOGUE.value,
                total_tokens=tokens,
                cost_usd=cost,
                http_status=status,
                started_at=start,
                finished_at=start if finished else None,
            )

        return [
            event(teacher_a, tokens=100, cost=Decimal("0.10"), status=200),
            event(teacher_b, tokens=300, cost=Decimal("0.50"), status=200),
            event(teacher_b, tokens=None, cost=None, status=500),
            # Still running: counted as a request, not as a failure.
            event(teacher_b, tokens=0, cost=Decimal(0), status=None, finished=False),
        ]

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
        "app.crud.admin_console.list_ai_usage_events", fake_list_ai_usage_events
    )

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
        ("get", "/api/v1/admin/ai/usage"),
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


def test_ai_usage_totals_failures_and_teachers(
    elevated_client: TestClient, store: FakeStore
) -> None:
    headers = _admin_headers(elevated_client, store)
    body = elevated_client.get("/api/v1/admin/ai/usage", headers=headers).json()
    assert body["month"] == datetime.now(UTC).strftime("%Y-%m")
    assert body["request_count"] == 4
    assert body["failed_count"] == 1
    assert body["teacher_count"] == 2
    # One call has unknown usage, so the totals are unknown, not a false sum.
    assert body["total_tokens"] is None
    assert body["cost_usd"] is None
    teachers = body["teachers"]
    assert [t["teacher"]["account_id"] for t in teachers] == ["ta", "tb"]
    assert teachers[0] == {
        "teacher": teachers[0]["teacher"],
        "request_count": 1,
        "total_tokens": 100,
        "cost_usd": 0.1,
        "failed_count": 0,
    }
    assert teachers[1]["failed_count"] == 1
    assert teachers[1]["cost_usd"] is None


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
