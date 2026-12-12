"""``/metrics``: Prometheus exposition for the monitoring stack."""

from fastapi.testclient import TestClient
from opentelemetry.instrumentation.utils import suppress_http_instrumentation
from prometheus_client.openmetrics.parser import (
    text_string_to_metric_families as parse_openmetrics,
)
from prometheus_client.parser import text_string_to_metric_families as parse_classic

from app.main import app

OPENMETRICS = "application/openmetrics-text; version=1.0.0"
CLASSIC = "text/plain; version=0.0.4"
HTTP_SAMPLE_NAMES = {
    "http_requests_total",
    "http_requests_created",
    "http_requests_inprogress",
    *(f"http_request_size_bytes{s}" for s in ("_count", "_sum", "_created")),
    *(f"http_response_size_bytes{s}" for s in ("_count", "_sum", "_created")),
    *(
        f"{histogram}{s}"
        for histogram in (
            "http_request_duration_seconds",
            "http_request_duration_highr_seconds",
        )
        for s in ("_bucket", "_count", "_sum", "_created")
    ),
}


def latency_samples(body: str, handler: str) -> list:
    return [
        sample
        for family in parse_openmetrics(body)
        if family.name == "http_request_duration_seconds"
        for sample in family.samples
        if sample.labels.get("handler") == handler
    ]


def sample_names(families) -> set[str]:
    return {sample.name for family in families for sample in family.samples}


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
    client.get("/metrics")
    body = client.get("/metrics").text
    assert 'handler="/api/v1/health"' not in body
    assert 'handler="/metrics"' not in body


def test_metrics_not_in_openapi() -> None:
    assert "/metrics" not in app.openapi()["paths"]


def test_openmetrics_latency_exemplar_is_the_request_trace(client: TestClient) -> None:
    trace_id = client.get("/api/v1/users/me").headers["X-Request-ID"]
    response = client.get("/metrics", headers={"Accept": OPENMETRICS})

    assert response.headers["content-type"].startswith("application/openmetrics-text")
    exemplars = [
        sample.exemplar.labels
        for sample in latency_samples(response.text, "/api/v1/users/me")
        if sample.exemplar
    ]
    assert {"trace_id": trace_id} in exemplars


def test_classic_format_keeps_metric_names_without_exemplars(
    client: TestClient,
) -> None:
    client.get("/api/v1/users/me")
    classic = client.get("/metrics", headers={"Accept": CLASSIC})
    openmetrics = client.get("/metrics", headers={"Accept": OPENMETRICS})

    assert classic.headers["content-type"].startswith("text/plain")
    assert "trace_id" in openmetrics.text
    assert "trace_id" not in classic.text
    names = sample_names(parse_classic(classic.text))
    assert {name for name in names if name.startswith("http_")} == HTTP_SAMPLE_NAMES
    assert sample_names(parse_openmetrics(openmetrics.text)) == names


def test_request_the_tracer_skips_gets_no_exemplar(client: TestClient) -> None:
    async def untraced(scope, receive, send) -> None:
        with suppress_http_instrumentation():
            await app(scope, receive, send)

    async def ok() -> None:
        return None

    # A route of its own: a bucket keeps the exemplar of an earlier request.
    app.add_api_route("/api/v1/test-untraced", ok)
    try:
        response = TestClient(untraced).get("/api/v1/test-untraced")
    finally:
        app.router.routes.pop()
    body = client.get("/metrics", headers={"Accept": OPENMETRICS}).text

    assert "X-Request-ID" not in response.headers
    samples = latency_samples(body, "/api/v1/test-untraced")
    count = next(s.value for s in samples if s.name.endswith("_count"))
    assert count == 1
    assert [s.exemplar for s in samples if s.exemplar] == []
