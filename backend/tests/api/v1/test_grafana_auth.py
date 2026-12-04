"""``GET /auth/grafana``: nginx auth_request check for the Grafana proxy."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.enums import UserRole
from app.core.yaml_config import yaml_config
from tests.api.v1.conftest import FakeStore, seed_user

PATH = "/api/v1/auth/grafana"


@pytest.fixture
def client(auth_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["admin"])
    return auth_client


def _login(client: TestClient, account: str) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"account_id": account, "password": "password1"}
    )
    assert response.status_code == 200


def test_without_cookie_is_401(client: TestClient) -> None:
    response = client.get(PATH)
    assert response.status_code == 401
    assert "X-Grafana-User" not in response.headers


def test_super_admin_gets_account_without_rotation(
    client: TestClient, store: FakeStore
) -> None:
    seed_user(store, account_id="admin", name="Admin")
    _login(client, "admin")
    tokens = dict(store.refresh_by_raw)

    for _ in range(3):
        response = client.get(PATH)
        assert response.status_code == 204
        assert response.headers["X-Grafana-User"] == "admin"
        assert "set-cookie" not in response.headers
        assert "authorization" not in response.headers
    # Every Grafana asset passes through this check: the session must not rotate.
    assert store.refresh_by_raw == tokens


def test_bearer_alone_is_not_enough(client: TestClient, store: FakeStore) -> None:
    seed_user(store, account_id="admin", name="Admin")
    login = client.post(
        "/api/v1/auth/login", json={"account_id": "admin", "password": "password1"}
    )
    client.cookies.clear()
    response = client.get(
        PATH, headers={"Authorization": login.headers["authorization"]}
    )
    assert response.status_code == 401


@pytest.mark.parametrize("account", ["stu1", "teach1"])
def test_non_admin_is_403(client: TestClient, store: FakeStore, account: str) -> None:
    role = UserRole.TEACHER if account == "teach1" else UserRole.USER
    seed_user(store, account_id=account, role=role)
    _login(client, account)
    assert client.get(PATH).status_code == 403


def test_admin_pending_password_change_is_403(
    client: TestClient, store: FakeStore
) -> None:
    seed_user(store, account_id="admin", name="Admin", must_change_password=True)
    _login(client, "admin")
    assert client.get(PATH).status_code == 403


def test_logged_out_is_401(client: TestClient, store: FakeStore) -> None:
    seed_user(store, account_id="admin", name="Admin")
    _login(client, "admin")
    raw = client.cookies.get("refresh_token")
    store.refresh_by_raw.clear()  # revoked (logout / password change)
    client.cookies.set("refresh_token", raw)
    assert client.get(PATH).status_code == 401


def test_not_in_openapi(client: TestClient) -> None:
    assert PATH not in client.get("/openapi.json").json()["paths"]
