from fastapi.testclient import TestClient
from opentelemetry.trace import SpanKind, format_trace_id

from app.main import app


def server_spans(telemetry):
    return [
        s for s in telemetry.spans.get_finished_spans() if s.kind is SpanKind.SERVER
    ]


def test_request_id_is_the_server_span_trace_id(client: TestClient, telemetry) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    response = client.get(f"/api/v1/admin/users/{missing}")

    (span,) = server_spans(telemetry)
    assert response.headers["X-Request-ID"] == format_trace_id(span.context.trace_id)
    assert span.name == "GET /api/v1/admin/users/{userId}"
    access = next(
        r.log_record
        for r in telemetry.logs.get_finished_logs()
        if r.log_record.body.startswith("GET /api/v1/admin/users/")
    )
    assert access.trace_id == span.context.trace_id


def test_polled_paths_are_not_traced(client: TestClient, telemetry) -> None:
    for path in ("/", "/metrics"):
        assert "X-Request-ID" not in client.get(path).headers
    assert server_spans(telemetry) == []


def test_unhandled_error_reaches_logs_with_its_trace_id(telemetry) -> None:
    async def fail() -> None:
        raise RuntimeError("synthetic failure")

    app.add_api_route("/api/v1/test-unhandled", fail)
    try:
        response = TestClient(app, raise_server_exceptions=False).get(
            "/api/v1/test-unhandled"
        )
    finally:
        app.router.routes.pop()

    assert response.status_code == 500
    (span,) = server_spans(telemetry)
    assert response.headers["X-Request-ID"] == format_trace_id(span.context.trace_id)
    (error,) = [
        r.log_record
        for r in telemetry.logs.get_finished_logs()
        if r.log_record.severity_text == "ERROR"
    ]
    assert error.trace_id == span.context.trace_id
    assert "RuntimeError: synthetic failure" in error.attributes["exception.stacktrace"]
