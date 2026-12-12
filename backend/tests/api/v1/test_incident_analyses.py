import time

import pytest
from fastapi.testclient import TestClient

from app.core.enums import UserRole
from app.core.yaml_config import yaml_config
from app.services import incident_evidence, incident_runner
from tests.api.v1.conftest import FakeStore, bearer_from, seed_user
from tests.fixtures.incident_analysis.fakes import TRACE_ID

URL = "/api/v1/admin/incident-analyses"
UNKNOWN = f"{URL}/00000000-0000-0000-0000-000000000000"


@pytest.fixture
def no_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every analysis fails while collecting: Tempo has no such trace."""
    monkeypatch.setattr(incident_runner, "_incidents", {})

    async def missing(trace_id: str):
        raise incident_evidence.EvidenceError("Tempo 找不到這個 trace")

    monkeypatch.setattr(incident_evidence, "collect", missing)


def _headers(
    client: TestClient, store: FakeStore, account: str, role: UserRole
) -> dict[str, str]:
    seed_user(store, account_id=account, role=role)
    response = client.post(
        "/api/v1/auth/login", json={"account_id": account, "password": "password1"}
    )
    assert response.status_code == 200
    return {"Authorization": bearer_from(response)}


@pytest.fixture
def admin(
    auth_client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> dict[str, str]:
    monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["admin"])
    return _headers(auth_client, store, "admin", UserRole.USER)


def test_start_then_read_until_the_analysis_ends(
    auth_client: TestClient, admin: dict[str, str], no_trace: None
) -> None:
    started = auth_client.post(URL, json={"trace_id": TRACE_ID.upper()}, headers=admin)

    assert started.status_code == 202
    body = started.json()
    assert (body["trace_id"], body["status"]) == (TRACE_ID, "queued")
    for _ in range(50):
        read = auth_client.get(f"{URL}/{body['id']}", headers=admin).json()
        if read["status"] == "failed":
            break
        time.sleep(0.02)
    assert read["error"] == "收集證據失敗：Tempo 找不到這個 trace"


def test_only_a_super_admin_may_start_or_read(
    auth_client: TestClient, store: FakeStore, admin: dict[str, str], no_trace: None
) -> None:
    teacher = _headers(auth_client, store, "teach1", UserRole.TEACHER)

    started = auth_client.post(URL, json={"trace_id": TRACE_ID}, headers=teacher)
    read = auth_client.get(UNKNOWN, headers=teacher)
    anonymous = auth_client.post(URL, json={"trace_id": TRACE_ID})

    assert (started.status_code, read.status_code) == (403, 403)
    assert anonymous.status_code == 401
    assert incident_runner._incidents == {}


def test_a_bad_trace_id_is_rejected(
    auth_client: TestClient, admin: dict[str, str], no_trace: None
) -> None:
    response = auth_client.post(URL, json={"trace_id": "not-a-trace"}, headers=admin)

    assert response.status_code == 422


def test_an_unknown_analysis_is_not_found(
    auth_client: TestClient, admin: dict[str, str], no_trace: None
) -> None:
    assert auth_client.get(UNKNOWN, headers=admin).status_code == 404
