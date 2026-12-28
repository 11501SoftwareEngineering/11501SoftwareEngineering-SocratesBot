"""Synthetic reproductions distinguish failure causes without live calls or leaked content."""

from uuid import uuid4

import httpx
import pytest
from opentelemetry import trace
from opentelemetry.trace import SpanKind, StatusCode
from pydantic import ValidationError

from app.core.config import settings
from app.services import ai_diagnostics as diagnostics
from app.services.ai_usage import SYSTEM_KEY
from app.services.dialogue_turn import StatusOut, _parse
from app.services.model_client import ModelCallError, OpenAIChatClient
from tests.conftest import messages_and_fields

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def events(telemetry):
    return [
        {
            **record.log_record.attributes,
            "trace_id": record.log_record.trace_id,
            "severity": record.log_record.severity_text,
        }
        for record in telemetry.logs.get_finished_logs()
        if record.log_record.body.startswith("ai_event ")
    ]


def exported(telemetry):
    return "".join(r.to_json() for r in telemetry.logs.get_finished_logs()) + "".join(
        s.to_json() for s in telemetry.spans.get_finished_spans()
    )


@pytest.mark.parametrize("failure", ["length", "json", "schema", "http"])
async def test_log_pinpoints_status_call_and_reason_without_content(
    monkeypatch, telemetry, failure
):
    monkeypatch.setattr(settings, "AI_TRACE_ENABLED", False)
    private = "PRIVATE-STUDENT-TEXT"

    def handler(request):
        return httpx.Response(
            503 if failure == "http" else 200,
            json={
                "id": "gen-synthetic",
                "model": "openai/gpt-6-luna",
                "usage": {
                    "completion_tokens": 1000,
                    "completion_tokens_details": {"reasoning_tokens": 900},
                },
                "choices": [
                    {
                        "finish_reason": "length" if failure == "length" else "stop",
                        "message": {
                            "content": "{" if failure == "json" else "{}",
                            "reasoning": private,
                        },
                    }
                ],
            },
        )

    with (
        trace.get_tracer(__name__).start_as_current_span("request") as request,
        pytest.raises(ModelCallError) as caught,
    ):
        parsed = await OpenAIChatClient(
            transport=httpx.MockTransport(handler)
        ).complete_object(
            name="dialogue_status",
            schema={},
            instructions=private,
            material=private,
            api_key="sk-test-secret",
            model="openai/gpt-6-luna",
            max_tokens=1000,
        )
        _parse(StatusOut, parsed)
    expected = {
        "length": "output_truncated",
        "json": "invalid_output_json",
        "schema": "schema_validation",
        "http": "provider_error",
    }[failure]
    assert caught.value.reason == expected
    records = events(telemetry)
    start = next(r for r in records if r["event"] == "call_started")
    response = next(r for r in records if r["event"] == "provider_response")
    error = next(r for r in records if r["event"] == "call_failed")
    assert start["max_output_tokens"] == 1000 and start["task"] == "dialogue_status"
    assert start["call_id"] == response["call_id"] == error["call_id"]
    assert error["reason"] == expected
    assert {r["trace_id"] for r in records} == {request.get_span_context().trace_id}
    assert start["severity"] == response["severity"] == "INFO"
    assert error["severity"] == "WARN"
    assert response["reasoning_tokens"] == 900 and response["completion_tokens"] == 1000
    assert private not in exported(telemetry)
    assert "sk-test-secret" not in exported(telemetry)


async def test_model_call_span_has_genai_attributes(monkeypatch, telemetry):
    monkeypatch.setattr(settings, "AI_TRACE_ENABLED", False)

    def handler(request):
        return httpx.Response(
            200,
            json={
                "id": "gen-1764840000-AbCdEf123",
                "model": "openai/gpt-6-luna",
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
            },
        )

    await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
        name="dialogue_status",
        schema={},
        instructions="x",
        material="x",
        model="openai/gpt-6-luna",
        max_tokens=1000,
        api_key=SYSTEM_KEY,
    )
    (span,) = telemetry.spans.get_finished_spans()
    call_id = next(r["call_id"] for r in events(telemetry))
    assert span.name == "chat openai/gpt-6-luna"
    assert span.kind is SpanKind.CLIENT
    assert span.status.status_code is StatusCode.UNSET
    assert dict(span.attributes) == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "openrouter",
        "gen_ai.request.model": "openai/gpt-6-luna",
        "gen_ai.request.max_tokens": 1000,
        "gen_ai.response.model": "openai/gpt-6-luna",
        "gen_ai.response.id": "gen-1764840000-AbCdEf123",
        "gen_ai.usage.input_tokens": 120,
        "gen_ai.usage.output_tokens": 30,
        "gen_ai.response.finish_reasons": ("stop",),
        "squicrates.ai.task": "dialogue_status",
        "squicrates.ai.call_id": call_id,
    }


async def test_failed_model_call_span_has_error_type(monkeypatch, telemetry):
    monkeypatch.setattr(settings, "AI_TRACE_ENABLED", False)

    def handler(request):
        return httpx.Response(503, json={"error": {"code": 503}})

    with pytest.raises(ModelCallError):
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
    (span,) = telemetry.spans.get_finished_spans()
    assert span.status.status_code is StatusCode.ERROR
    assert span.attributes["error.type"] == "provider_error"


async def test_job_span_is_a_child_of_the_request_that_started_it(telemetry):
    @diagnostics.job_scope("report")
    async def job(ident):
        diagnostics.emit("report_progress_compacted")

    attempt = uuid4()
    with trace.get_tracer(__name__).start_as_current_span("request") as request:
        await job(attempt)
    job_span = next(
        s for s in telemetry.spans.get_finished_spans() if s.name == "report job"
    )
    (record,) = events(telemetry)
    assert job_span.parent.span_id == request.get_span_context().span_id
    assert job_span.attributes["squicrates.job.id"] == str(attempt)
    assert record["job_id"] == str(attempt) and record["job_kind"] == "report"
    assert record["trace_id"] == request.get_span_context().trace_id


def test_event_field_named_like_a_log_record_attribute_is_kept(telemetry):
    diagnostics.emit("provider_retry", name="dialogue", args=2)
    (record,) = events(telemetry)
    assert record["ai_name"] == "dialogue" and record["ai_args"] == 2


async def test_raw_trace_opt_in_dev_only_redacts_credentials_and_reasoning(
    monkeypatch, tmp_path, caplog
):
    monkeypatch.setattr(diagnostics, "TRACE_DIR", tmp_path)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "AI_TRACE_ENABLED", False)
    response = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "content": "synthetic visible reply",
                        "reasoning": "hidden reasoning",
                        "api_key": "sk-test-secret",
                    }
                }
            ],
            "sk-test-secret": "echoed key",
            "password": "password-value",
        },
    )
    diagnostics.write_trace(response, {}, "sk-test-secret")
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(settings, "AI_TRACE_ENABLED", True)
    diagnostics.write_trace(response, {}, "sk-test-secret")
    text = next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8")
    assert "synthetic visible reply" in text
    assert (
        "sk-test-secret" not in text
        and "hidden reasoning" not in text
        and "password-value" not in text
    )
    assert "synthetic visible reply" not in messages_and_fields(caplog)
    before = len(list(tmp_path.iterdir()))
    monkeypatch.setattr(settings, "APP_ENV", "production")
    diagnostics.write_trace(response, {}, "sk-test-secret")
    assert len(list(tmp_path.iterdir())) == before
    assert next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8") == text


async def test_bad_provider_metadata_does_not_break_valid_completion(monkeypatch):
    monkeypatch.setattr(settings, "AI_TRACE_ENABLED", False)

    def handler(request):
        return httpx.Response(
            200, json={"choices": [{"finish_reason": {}, "message": {"content": "{}"}}]}
        )

    assert (
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
        == {}
    )


async def test_async_requests_and_jobs_have_separate_correlation():
    import asyncio

    captured = []

    @diagnostics.job_scope("report")
    async def job(ident):
        await asyncio.sleep(0)
        captured.append(dict(diagnostics._context.get()))

    a, b = uuid4(), uuid4()
    await asyncio.gather(job(a), job(b))
    assert {r["job_id"] for r in captured} == {str(a), str(b)}
    assert diagnostics._context.get() is None


def test_validation_log_does_not_echo_extra_field_text(telemetry):
    try:
        StatusOut.model_validate({"PRIVATE-STUDENT-TEXT": "private"})
    except ValidationError as exc:
        diagnostics.validation_failure("StatusOut", exc)
    (record,) = events(telemetry)
    assert record["severity"] == "WARN"
    assert {"location": ("extra_field",), "type": "extra_forbidden"} in record["errors"]
    assert "PRIVATE-STUDENT-TEXT" not in exported(telemetry)


def test_sql_logging_is_opt_in():
    assert type(settings).model_fields["SQL_ECHO"].default is False
