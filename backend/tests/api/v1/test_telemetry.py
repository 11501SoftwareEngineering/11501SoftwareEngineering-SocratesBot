from fastapi.testclient import TestClient
from opentelemetry.trace import SpanKind, format_trace_id
from pydantic import BaseModel, ValidationError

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
    assert error.attributes["exception.stacktrace"].endswith(
        'in fail\n    raise RuntimeError("synthetic failure")\nRuntimeError'
    )


def test_exception_messages_are_not_exported(telemetry) -> None:
    private = "my-private-answer-42"

    class Answer(BaseModel):
        steps: int

    async def fail() -> None:
        try:
            Answer.model_validate({"steps": private})
        except ValidationError as exc:
            raise RuntimeError(f"could not read {private}") from exc

    app.add_api_route("/api/v1/test-unhandled", fail)
    try:
        TestClient(app, raise_server_exceptions=False).get("/api/v1/test-unhandled")
    finally:
        app.router.routes.pop()

    (span,) = server_spans(telemetry)
    (event,) = [e for e in span.events if e.name == "exception"]
    (error,) = [
        r.log_record
        for r in telemetry.logs.get_finished_logs()
        if r.log_record.severity_text == "ERROR"
    ]
    exported = [s.to_json() for s in telemetry.spans.get_finished_spans()] + [
        r.to_json() for r in telemetry.logs.get_finished_logs()
    ]
    assert not [text for text in exported if private in text]
    assert span.status.description == "RuntimeError"
    assert "exception.message" not in event.attributes
    for stacktrace in (
        event.attributes["exception.stacktrace"],
        error.attributes["exception.stacktrace"],
    ):
        assert "\npydantic_core._pydantic_core.ValidationError\n" in stacktrace
        assert "The above exception was the direct cause" in stacktrace
        assert "in fail\n" in stacktrace
        assert stacktrace.endswith("\nRuntimeError")
