"""Admin account create/delete and elevation tests (fake store; no PostgreSQL)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.core.enums import UserRole
from app.core.yaml_config import yaml_config
from tests.api.v1.conftest import FakeStore, bearer_from, seed_user


@pytest.fixture
def elevated_client(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["admin"])
    return auth_client


def _login(client: TestClient, account: str, password: str = "password1") -> str:
    login = client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": password},
    )
    assert login.status_code == 200
    return bearer_from(login)


def _seed_admin_and_login(
    client: TestClient,
    store: FakeStore,
    account: str = "admin",
    password: str = "password1",
) -> str:
    """Bootstrap an elevated admin without public register (reserved names)."""
    seed_user(store, account_id=account, password=password, name="Admin")
    return _login(client, account, password)


def _register_and_login(
    client: TestClient, account: str, password: str = "password1", name: str = "User"
) -> str:
    client.post(
        "/api/v1/auth/register",
        json={"account_id": account, "password": password, "name": name},
    )
    return _login(client, account, password)


def test_elevated_login_and_me_return_superadmin_role(
    elevated_client: TestClient, store: FakeStore
) -> None:
    """Config elevation surfaces as only ``[SUPERADMIN]`` on login and /users/me."""
    seed_user(store, account_id="admin", password="password1", name="Admin")
    login = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "admin", "password": "password1"},
    )
    assert login.status_code == 200
    assert login.json()["role"] == ["SUPERADMIN"]
    assert store.users_by_account["admin"].role == UserRole.USER.value

    me = elevated_client.get(
        "/api/v1/users/me",
        headers={"Authorization": bearer_from(login)},
    )
    assert me.status_code == 200
    assert me.json()["role"] == ["SUPERADMIN"]


def test_non_elevated_login_keeps_db_role(
    elevated_client: TestClient,
) -> None:
    elevated_client.post(
        "/api/v1/auth/register",
        json={"account_id": "peon", "password": "password1", "name": "Peon"},
    )
    login = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "peon", "password": "password1"},
    )
    assert login.status_code == 200
    assert login.json()["role"] == ["USER"]


@pytest.mark.parametrize("db_role", [UserRole.USER, UserRole.TEACHER])
def test_admin_cannot_use_student_or_teacher_api(
    elevated_client: TestClient, store: FakeStore, db_role: UserRole
) -> None:
    """The stored role gives an admin nothing; account and admin APIs still work."""
    seed_user(store, account_id="admin", role=db_role)
    headers = {"Authorization": _login(elevated_client, "admin")}
    allowed = ("/admin/", "/auth/", "/health")
    checked = 0

    # Every other endpoint, so a new one that forgets the guard fails here.
    for path, operations in elevated_client.app.openapi()["paths"].items():
        route = path.removeprefix("/api/v1")
        if route == path:
            continue  # outside the versioned API (root health check)
        if route.startswith(allowed) or route in ("/users/me", "/users/me/preferences"):
            continue
        url = re.sub(r"{\w+}", "00000000-0000-4000-8000-000000000201", path)
        for method in operations:
            refused = elevated_client.request(method, url, headers=headers)
            assert refused.status_code == 403, (method, path, refused.text)
            assert refused.json()["detail"] == (
                "Admin accounts cannot use student or teacher features"
            )
            checked += 1
    assert checked > 40

    me = elevated_client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == ["SUPERADMIN"]
    language = elevated_client.patch(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"preferred_language": "en"},
    )
    assert language.status_code == 200
    created = elevated_client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={"account_id": "t1", "name": "Teacher", "role": "TEACHER"},
    )
    assert created.status_code == 200


def test_non_elevated_forbidden(elevated_client: TestClient) -> None:
    bearer = _register_and_login(elevated_client, "peon")
    response = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": bearer},
        json={"account_id": "t1", "name": "Teacher", "role": "TEACHER"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"


def test_admin_unauthenticated(elevated_client: TestClient) -> None:
    response = elevated_client.post(
        "/api/v1/admin/users",
        json={"account_id": "t1", "name": "Teacher", "role": "TEACHER"},
    )
    assert response.status_code == 401


def test_register_reserved_super_admin_account(
    elevated_client: TestClient,
) -> None:
    response = elevated_client.post(
        "/api/v1/auth/register",
        json={"account_id": "admin", "password": "password1", "name": "Squat"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Account name reserved"


def test_create_teacher_reserved_account_name(
    elevated_client: TestClient, store: FakeStore
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    response = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": admin_bearer},
        json={"account_id": "admin", "name": "Should Fail", "role": "TEACHER"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Account name reserved"


def test_create_user_strips_account_id(
    elevated_client: TestClient, store: FakeStore
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)

    def create(account_id: str):
        return elevated_client.post(
            "/api/v1/admin/users",
            headers={"Authorization": admin_bearer},
            json={"account_id": account_id, "name": "Padded", "role": "USER"},
        )

    # Padding must not slip past the reserved-name check.
    reserved = create(" admin ")
    assert reserved.status_code == 400
    assert reserved.json()["detail"] == "Account name reserved"
    assert create("   ").status_code == 422
    created = create("  padded  ")
    assert created.status_code == 200
    assert created.json()["account_id"] == "padded"


def test_create_delete_teacher(elevated_client: TestClient, store: FakeStore) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)

    created = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": admin_bearer},
        json={"account_id": "teach1", "name": "Teach One", "role": "TEACHER"},
    )
    assert created.status_code == 200
    body = created.json()
    assert body["account_id"] == "teach1"
    assert body["role"] == "TEACHER"
    assert "message" in body
    initial_password = body["password"]
    assert isinstance(initial_password, str) and len(initial_password) >= 8

    teacher_id = store.users_by_account["teach1"].id

    teacher_login = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "teach1", "password": initial_password},
    )
    assert teacher_login.status_code == 200
    assert teacher_login.json()["role"] == ["TEACHER"]
    assert teacher_login.json()["must_change_password"] is True

    deleted = elevated_client.delete(
        f"/api/v1/admin/users/{teacher_id}",
        headers={"Authorization": admin_bearer},
    )
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert "teach1" not in store.users_by_account
    assert (
        elevated_client.post(
            "/api/v1/auth/login",
            json={"account_id": "teach1", "password": initial_password},
        ).status_code
        == 401
    )


def test_create_teacher_duplicate(
    elevated_client: TestClient, store: FakeStore
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    payload = {"account_id": "dup", "name": "Dup", "role": "USER"}
    assert (
        elevated_client.post(
            "/api/v1/admin/users",
            headers={"Authorization": admin_bearer},
            json=payload,
        ).status_code
        == 200
    )
    again = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": admin_bearer},
        json=payload,
    )
    assert again.status_code == 400
    assert again.json()["detail"] == "Account already exists"


def test_create_delete_student(elevated_client: TestClient, store: FakeStore) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    created = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": admin_bearer},
        json={"account_id": "stu1", "name": " Student One ", "role": "USER"},
    )
    assert created.status_code == 200
    assert created.json()["role"] == "USER"
    assert created.json()["name"] == "Student One"
    password = created.json()["password"]

    login = elevated_client.post(
        "/api/v1/auth/login", json={"account_id": "stu1", "password": password}
    )
    assert login.json()["role"] == ["USER"]
    assert login.json()["must_change_password"] is True

    student_id = store.users_by_account["stu1"].id
    deleted = elevated_client.delete(
        f"/api/v1/admin/users/{student_id}",
        headers={"Authorization": admin_bearer},
    )
    assert deleted.status_code == 204
    assert "stu1" not in store.users_by_account


def test_create_user_rejects_admin_role(
    elevated_client: TestClient, store: FakeStore
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    response = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": admin_bearer},
        json={"account_id": "x1", "name": "X", "role": "SUPERADMIN"},
    )
    assert response.status_code == 422
    assert "x1" not in store.users_by_account


def test_delete_unknown_user_or_elevated_admin(
    elevated_client: TestClient, store: FakeStore
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    missing = elevated_client.delete(
        "/api/v1/admin/users/00000000-0000-0000-0000-000000000001",
        headers={"Authorization": admin_bearer},
    )
    assert missing.status_code == 404

    admin_id = store.users_by_account["admin"].id
    elevated = elevated_client.delete(
        f"/api/v1/admin/users/{admin_id}",
        headers={"Authorization": admin_bearer},
    )
    assert elevated.status_code == 403
    assert "admin" in store.users_by_account


def test_delete_elevated_teacher_forbidden(
    elevated_client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    elevated_teacher = seed_user(
        store,
        account_id="elevated-teacher",
        name="Elevated Teacher",
        role=UserRole.TEACHER,
    )
    monkeypatch.setattr(
        yaml_config,
        "SUPER_ADMIN_ACCOUNTS",
        ["admin", "elevated-teacher"],
    )

    response = elevated_client.delete(
        f"/api/v1/admin/users/{elevated_teacher.id}",
        headers={"Authorization": admin_bearer},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Cannot delete elevated admin account"
    assert "elevated-teacher" in store.users_by_account


def test_teacher_must_change_password_gate(
    elevated_client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_bearer = _seed_admin_and_login(elevated_client, store)
    created = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": admin_bearer},
        json={"account_id": "gated", "name": "Gated", "role": "TEACHER"},
    )
    assert created.status_code == 200
    initial_password = created.json()["password"]

    teacher_login = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "gated", "password": initial_password},
    )
    teacher_bearer = bearer_from(teacher_login)
    assert teacher_login.json()["must_change_password"] is True

    blocked = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": teacher_bearer},
        json={"account_id": "other1", "name": "Other", "role": "TEACHER"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"] == "Password change required"

    me = elevated_client.get(
        "/api/v1/users/me",
        headers={"Authorization": teacher_bearer},
    )
    assert me.status_code == 200
    assert me.json()["must_change_password"] is True

    changed = elevated_client.put(
        "/api/v1/auth/password",
        headers={"Authorization": teacher_bearer},
        json={"old_password": initial_password, "new_password": "password2"},
    )
    assert changed.status_code == 200
    teacher_bearer = bearer_from(changed)  # the old one is revoked

    monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["admin", "gated"])
    allowed = elevated_client.post(
        "/api/v1/admin/users",
        headers={"Authorization": teacher_bearer},
        json={"account_id": "other1", "name": "Other", "role": "TEACHER"},
    )
    assert allowed.status_code == 200

    relogin = elevated_client.post(
        "/api/v1/auth/login",
        json={"account_id": "gated", "password": "password2"},
    )
    assert relogin.json()["must_change_password"] is False
