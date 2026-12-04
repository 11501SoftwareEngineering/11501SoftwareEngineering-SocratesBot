"""``/metrics``: Prometheus exposition for the monitoring stack."""

from fastapi.testclient import TestClient

from app.main import app


def test_metrics_use_route_templates(client: TestClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    client.get(f"/api/v1/admin/users/{missing}")
    body = client.get("/metrics").text

    assert "http_requests_total" in body
    assert 'handler="/api/v1/admin/users/{userId}"' in body
    assert missing not in body
    # Statuses stay ungrouped so 401 / 429 can be charted on their own.
    assert 'status="401"' in body


def test_metrics_skip_internal_routes(client: TestClient) -> None:
    client.get("/api/v1/health")
    client.get("/api/v1/auth/grafana")
    client.get("/metrics")
    body = client.get("/metrics").text
    assert 'handler="/api/v1/health"' not in body
    assert 'handler="/metrics"' not in body
    assert 'handler="/api/v1/auth/grafana"' not in body


def test_metrics_not_in_openapi() -> None:
    assert "/metrics" not in app.openapi()["paths"]
