"""Actual provider attempts, unknown values, retries and current-month aggregation."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import BaseModel, ValidationError

from app.services import ai_diagnostics, ai_usage, model_client
from app.services.ai_usage import SYSTEM_KEY, AttributedKey, aggregate, usage_fields
from app.services.model_client import ModelCallError, OpenAIChatClient
from tests.conftest import messages_and_fields

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def row(stage="dialogue", **overrides):
    return SimpleNamespace(
        stage=stage,
        input_tokens=10,
        output_tokens=3,
        total_tokens=13,
        cost_usd=Decimal("0.0001"),
        finished_at=datetime(2026, 11, 21, tzinfo=UTC),
        started_at=datetime(2026, 11, 21, tzinfo=UTC),
        status="success",
        **overrides,
    )


def test_empty_month_has_zero_tokens_but_no_priced_cost():
    body = aggregate([], "2026-11")
    assert body.request_count == 0 and body.total_tokens == 0 and body.cost_usd is None
    assert [r.stage for r in body.by_stage] == [
        "setup",
        "dialogue",
        "report",
        "summary",
    ]
    assert body.updated_at is None


def test_stage_aggregation_and_unknown_are_not_fabricated_zero():
    a, b = row(), row("report")
    b.cost_usd = None
    b.input_tokens = None
    b.total_tokens = None
    result = aggregate([a, b], "2026-11")
    assert result.request_count == 2 and result.output_tokens == 6
    assert (
        result.input_tokens is None
        and result.total_tokens is None
        and result.cost_usd is None
    )
    assert result.by_stage[1].cost_usd == 0.0001 and result.by_stage[2].cost_usd is None
    a.cost_usd = b.cost_usd = Decimal(0)
    assert aggregate([a, b], "2026-11").cost_usd == 0.0


@pytest.mark.parametrize("status", ["failed", "pending"])
def test_calls_without_usage_that_did_not_succeed_count_as_zero(status):
    known, other = row(), row("setup")
    other.status = status
    other.input_tokens = other.output_tokens = other.total_tokens = None
    other.cost_usd = None
    result = aggregate([known, other], "2026-11")
    assert result.request_count == 2
    assert (result.input_tokens, result.output_tokens, result.total_tokens) == (
        10,
        3,
        13,
    )
    assert result.cost_usd == 0.0001 and result.cost_source == "openrouter"
    assert result.by_stage[0].total_tokens == 0 and result.by_stage[0].cost_usd == 0


@pytest.mark.parametrize(
    "usage",
    [
        {},
        {
            "prompt_tokens": -1,
            "completion_tokens": True,
            "total_tokens": "13",
            "cost": "NaN",
        },
        {"cost": "Infinity"},
        [],
    ],
)
def test_bad_or_missing_usage_remains_unknown(usage):
    fields = usage_fields(httpx.Response(200, json={"usage": usage}))
    assert fields == {"http_status": 200}


def test_usage_uses_actual_account_charge_not_upstream_or_catalog_estimates():
    fields = usage_fields(
        httpx.Response(
            200,
            json={
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 5,
                    "total_tokens": 16,
                    "cost": 0,
                    "cost_details": {"upstream_inference_cost": 9},
                }
            },
        )
    )
    assert fields["cost_usd"] == 0 and fields["total_tokens"] == 16
    assert usage_fields(httpx.Response(502, text="private failure")) == {
        "http_status": 502
    }


@pytest.mark.parametrize(
    "task,stage",
    [
        ("inquiry_setup", "setup"),
        ("inquiry_opening", "setup"),
        ("dialogue_context_summary", "dialogue"),
        ("dialogue_validity", "dialogue"),
        ("dialogue_status", "dialogue"),
        ("dialogue_ask_for_reason", "dialogue"),
        ("dialogue_planning", "dialogue"),
        ("personal_report", "report"),
        ("class_summary", "summary"),
        ("summary_discussion", "summary"),
    ],
)
def test_all_model_tasks_have_a_usage_stage(task, stage):
    assert ai_usage.task_stage(task) == stage


async def test_retries_each_recorded_even_when_success_output_cannot_parse(monkeypatch):
    key = AttributedKey("sk-test-private", uuid4(), "teacher")
    ids = [uuid4(), uuid4()]
    begin, finish = AsyncMock(side_effect=ids), AsyncMock()
    monkeypatch.setattr(ai_usage, "begin", begin)
    monkeypatch.setattr(ai_usage, "finish", finish)
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        if count == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "0"},
                json={"error": {"message": "private"}},
            )
        return httpx.Response(
            200,
            json={
                "usage": {
                    "prompt_tokens": 4,
                    "completion_tokens": 1000,
                    "total_tokens": 1004,
                    "cost": 0.01,
                },
                "choices": [{"finish_reason": "length", "message": {"content": "{}"}}],
            },
        )

    client = OpenAIChatClient(transport=httpx.MockTransport(handler))
    with pytest.raises(ModelCallError):
        await client.complete_object(
            name="dialogue_status",
            schema={},
            instructions="private",
            material="private",
            model="test-model",
            api_key=key,
        )
    assert begin.await_count == finish.await_count == 2
    assert begin.await_args.args == (key, "dialogue_status", "test-model")
    assert finish.await_args.args[0] == ids[1]
    assert usage_fields(finish.await_args.args[1])["total_tokens"] == 1004


async def test_start_write_failure_stops_before_provider_call(monkeypatch):
    monkeypatch.setattr(ai_usage, "begin", AsyncMock(side_effect=RuntimeError("db")))
    dispatched = False

    def handler(request):
        nonlocal dispatched
        dispatched = True
        return httpx.Response(200, json={})

    with pytest.raises(ModelCallError) as caught:
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
    assert caught.value.status_code == 503 and not dispatched


async def test_transport_failure_records_failed_attempt(monkeypatch):
    ident = uuid4()
    monkeypatch.setattr(ai_usage, "begin", AsyncMock(return_value=ident))
    finish = AsyncMock()
    monkeypatch.setattr(ai_usage, "finish", finish)

    def handler(request):
        raise httpx.ConnectError("private", request=request)

    with pytest.raises(ModelCallError):
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
    finish.assert_awaited_once()
    assert finish.await_args.args == (ident, None)
    assert finish.await_args.kwargs["failure"] == "transport_error"
    assert isinstance(finish.await_args.kwargs["latency_ms"], int)


async def test_read_month_filters_owner_and_excludes_next_utc_month():
    teacher_id = uuid4()
    db = AsyncMock()
    db.scalars.return_value = []
    await ai_usage.read_month(
        db, teacher_id, now=datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
    )
    values = db.scalars.await_args.args[0].compile().params.values()
    assert teacher_id in values
    assert (
        datetime(2026, 12, 1, tzinfo=UTC) in values
        and datetime(2027, 1, 1, tzinfo=UTC) in values
    )


async def test_completion_write_failure_does_not_recall_provider_or_expose_body(
    monkeypatch, caplog
):
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.execute.side_effect = RuntimeError("private-secret")
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    await ai_usage.finish(uuid4(), httpx.Response(200, json={"usage": {"cost": 0.3}}))
    assert "ai_usage_completion_unavailable" in messages_and_fields(caplog)
    assert "private-secret" not in messages_and_fields(caplog)


OPENROUTER_BODY = {
    "id": "gen-1764840000-AbCdEf123",
    "provider": "OpenAI",
    "model": "openai/gpt-5-mini",
    "object": "chat.completion",
    "created": 1764840000,
    "choices": [
        {
            "index": 0,
            "finish_reason": "stop",
            "native_finish_reason": "completed",
            "message": {"role": "assistant", "content": '{"ok": true}'},
        }
    ],
    "usage": {
        "prompt_tokens": 1200,
        "completion_tokens": 300,
        "total_tokens": 1500,
        "cost": 0.00042,
        "is_byok": False,
        "prompt_tokens_details": {"cached_tokens": 1024},
        "completion_tokens_details": {"reasoning_tokens": 128},
        "cost_details": {"upstream_inference_cost": None},
    },
}


def test_response_metadata_reads_openrouter_fields():
    assert ai_usage.response_metadata(OPENROUTER_BODY) == {
        "provider_request_id": "gen-1764840000-AbCdEf123",
        "actual_model": "openai/gpt-5-mini",
        "provider_name": "OpenAI",
        "finish_reason": "stop",
        "reasoning_tokens": 128,
        "cached_tokens": 1024,
        "choice_error": False,
    }


def test_response_metadata_drops_unsafe_or_malformed_values():
    facts = ai_usage.response_metadata(
        {
            "id": "gen-sk-or-v1-leak",
            "provider": "<script>",
            "model": "bad model name",
            "choices": [{"finish_reason": "weird", "error": {"code": 502}}],
            "usage": {
                "prompt_tokens_details": {"cached_tokens": -1},
                "completion_tokens_details": {"reasoning_tokens": "12"},
            },
        }
    )
    assert facts == {
        "provider_request_id": None,
        "actual_model": None,
        "provider_name": None,
        "finish_reason": "other",
        "reasoning_tokens": None,
        "cached_tokens": None,
        "choice_error": True,
    }
    assert ai_usage.response_metadata(["not", "a", "dict"]) == {}


@pytest.mark.parametrize(
    "response,failure,status,reason",
    [
        (httpx.Response(200, json=OPENROUTER_BODY), None, "success", None),
        (
            httpx.Response(429, json={"error": {"code": 429}}),
            None,
            "failed",
            "http_429",
        ),
        (
            httpx.Response(
                200, json={"choices": [{"finish_reason": "length", "message": {}}]}
            ),
            None,
            "failed",
            "output_truncated",
        ),
        (
            httpx.Response(
                200, json={"choices": [{"finish_reason": "content_filter"}]}
            ),
            None,
            "failed",
            "content_filter",
        ),
        (
            httpx.Response(200, json={"choices": [{"error": {"code": 502}}]}),
            None,
            "failed",
            "provider_error",
        ),
        (
            httpx.Response(200, json={"choices": [{"finish_reason": "error"}]}),
            None,
            "failed",
            "provider_error",
        ),
        (httpx.Response(200, content=b"not json"), None, "success", None),
        (None, "transport_error", "failed", "transport_error"),
    ],
)
def test_outcome_fields(response, failure, status, reason):
    fields = ai_usage.outcome_fields(response, failure=failure)
    assert fields["status"] == status
    assert fields["error_reason"] == reason


async def test_begin_records_course_and_remembers_attempt(monkeypatch):
    added = []
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.add = lambda row: (setattr(row, "id", uuid4()), added.append(row))
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    course_id = uuid4()
    key = AttributedKey("sk-private", uuid4(), "server", course_id)

    event_id = await ai_usage.begin(key, "dialogue_status", "m")

    assert added[0].course_id == course_id
    assert added[0].credential_source == "server"
    assert added[0].status == "pending"
    assert ai_usage._last_event.get() == event_id


async def test_finish_writes_outcome_and_latency(monkeypatch):
    db = AsyncMock()
    db.__aenter__.return_value = db
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    await ai_usage.finish(
        uuid4(), httpx.Response(200, json=OPENROUTER_BODY), latency_ms=812
    )
    params = db.execute.await_args.args[0].compile().params
    assert params["status"] == "success"
    assert params["latency_ms"] == 812
    assert params["provider_request_id"] == "gen-1764840000-AbCdEf123"
    assert params["cached_tokens"] == 1024


def _remember_attempt(monkeypatch, ident):
    async def begin(*_args):
        ai_usage._last_event.set(ident)
        return ident

    monkeypatch.setattr(ai_usage, "begin", begin)
    monkeypatch.setattr(ai_usage, "finish", AsyncMock())
    mark = AsyncMock()
    monkeypatch.setattr(ai_usage, "mark_failed", mark)
    return mark


async def test_rejected_output_marks_the_attempt_failed(monkeypatch):
    ident = uuid4()
    mark = _remember_attempt(monkeypatch, ident)

    def handler(request):
        return httpx.Response(
            200, json={"choices": [{"message": {"refusal": "no", "content": None}}]}
        )

    with pytest.raises(ModelCallError):
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
    await asyncio.sleep(0)
    mark.assert_awaited_once_with(ident, "model_refusal")
    assert ai_usage._last_event.get() is None


async def test_schema_validation_failure_marks_the_attempt_failed(monkeypatch):
    ident = uuid4()
    mark = _remember_attempt(monkeypatch, ident)
    ai_usage._last_event.set(ident)

    class Shape(BaseModel):
        reply: str

    with pytest.raises(ValidationError) as caught:
        Shape.model_validate({})
    ai_diagnostics.validation_failure("Shape", caught.value)
    await asyncio.sleep(0)
    mark.assert_awaited_once_with(ident, "schema_validation")


async def test_timeout_marks_the_attempt_timeout(monkeypatch):
    ident = uuid4()
    mark = _remember_attempt(monkeypatch, ident)
    monkeypatch.setattr(
        model_client,
        "limits_for",
        lambda _name: model_client.TaskLimits(
            timeout_s=0.01, max_tokens=10, low_reasoning=False
        ),
    )

    async def handler(request):
        await asyncio.sleep(1)
        return httpx.Response(200, json=OPENROUTER_BODY)

    with pytest.raises(ModelCallError) as caught:
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
    assert caught.value.reason == "timeout"
    mark.assert_awaited_once_with(ident, "timeout")


def test_flag_without_running_loop_or_attempt_is_a_no_op():
    ai_usage._last_event.set(None)
    ai_usage.flag_output_failure("schema_validation")
    ai_usage._last_event.set(uuid4())
    ai_usage.flag_output_failure("schema_validation")
    assert ai_usage._last_event.get() is None


async def test_httpx_timeout_is_recorded_as_timeout(monkeypatch):
    ident = uuid4()
    monkeypatch.setattr(ai_usage, "begin", AsyncMock(return_value=ident))
    finish = AsyncMock()
    monkeypatch.setattr(ai_usage, "finish", finish)

    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(model_client.ModelTimeoutError):
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="x",
            material="x",
            api_key=SYSTEM_KEY,
        )
    assert finish.await_args.kwargs["failure"] == "timeout"


async def test_unattributed_attempt_forgets_the_previous_one():
    # A failure after this call must not mark the earlier (successful) row.
    ai_usage._last_event.set(uuid4())
    assert await ai_usage.begin("sk-plain", "dialogue_status", "m") is None
    assert ai_usage._last_event.get() is None


async def test_begin_records_the_activity_but_no_conversation(monkeypatch):
    added = []
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.add = lambda row: (setattr(row, "id", uuid4()), added.append(row))
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    topic_id = uuid4()
    key = AttributedKey("sk-private", uuid4(), "server", topic_id=topic_id)

    await ai_usage.begin(key, "dialogue_status", "m")

    assert added[0].topic_id == topic_id
    assert not hasattr(added[0], "session_id")


async def test_attach_topic_links_only_this_contexts_attempts(monkeypatch):
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.add = lambda row: setattr(row, "id", uuid4())
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    key = AttributedKey("sk-private", uuid4(), "server")

    async def design_calls():
        first = await ai_usage.begin(key, "inquiry_setup", "m")
        second = await ai_usage.begin(key, "inquiry_setup", "m")
        return first, second

    first, second = await asyncio.create_task(design_calls())
    # A separate context: nothing of its own to link.
    await ai_usage.attach_topic(uuid4())
    db.execute.assert_not_awaited()

    async def create_topic():
        own = await ai_usage.begin(key, "inquiry_setup", "m")
        await ai_usage.attach_topic(topic := uuid4())
        return own, topic

    own, topic = await asyncio.create_task(create_topic())
    # The attempt and its payload are both linked.
    events, payloads = (
        call.args[0].compile().params for call in db.execute.await_args_list
    )
    assert events["topic_id"] == payloads["topic_id"] == topic
    # Only the attempt made in this context, not the other task's two.
    assert events["id_1"] == payloads["event_id_1"] == [own]
    assert first != own and second != own


def test_payload_fields_redact_keys_and_truncate(monkeypatch):
    monkeypatch.setattr(ai_usage, "MAX_RESPONSE_CHARS", 40)
    monkeypatch.setattr(ai_usage, "_configured_secrets", lambda: ["server-pool-key"])
    request = {
        "model": "m",
        "messages": [
            {"role": "user", "content": "my key is sk-or-v1-abc123def456ghi789 ok"}
        ],
        "note": "server-pool-key and own-teacher-key",
    }
    response = httpx.Response(200, text="own-teacher-key " + "x" * 100)

    fields = ai_usage.payload_fields(request, response, secret="own-teacher-key")

    dumped = str(fields["request_json"])
    assert (
        "sk-or-v1-abc123def456ghi789" not in dumped and "server-pool-key" not in dumped
    )
    assert "own-teacher-key" not in dumped
    assert fields["request_json"]["messages"][0]["content"].startswith("my key is")
    assert fields["response_text"].startswith(ai_usage.REDACTED)
    assert len(fields["response_text"]) <= 40 and fields["response_truncated"] is True
    assert request["note"] == "server-pool-key and own-teacher-key"  # not mutated


def test_redact_leaves_words_that_only_contain_sk(monkeypatch):
    monkeypatch.setattr(ai_usage, "_configured_secrets", lambda: [])
    text = "a risk-free plan, task-based work, sk-short"
    assert ai_usage.redact(text) == text
    assert ai_usage.redact("use sk-or-v1-0123456789abcdef0123") == (
        f"use {ai_usage.REDACTED}"
    )


def test_payload_fields_keep_the_structure_with_an_odd_key(monkeypatch):
    # A key with a quote, or one that is short, must not cut the JSON apart.
    monkeypatch.setattr(ai_usage, "_configured_secrets", lambda: ['"'])
    request = {"model": "m", "temperature": 0.2, "messages": [{"content": 'say "hi"'}]}

    fields = ai_usage.payload_fields(request, None, secret="m")

    r = ai_usage.REDACTED
    assert fields["request_json"] == {
        f"{r}odel": r,
        f"te{r}perature": 0.2,
        f"{r}essages": [{"content": f"say {r}hi{r}"}],
    }


def test_payload_fields_without_a_response_keep_the_request():
    fields = ai_usage.payload_fields({"model": "m"}, None)
    assert fields == {
        "request_json": {"model": "m"},
        "response_text": None,
        "response_truncated": False,
    }


async def test_finish_stores_the_payload_apart_from_the_ledger(monkeypatch):
    added = []
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.add = added.append
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    event_id = uuid4()

    await ai_usage.finish(
        event_id,
        httpx.Response(200, json=OPENROUTER_BODY),
        request_payload={"model": "m", "messages": []},
        secret="sk-private",
    )

    (payload,) = added
    assert payload.event_id == event_id
    assert payload.request_json == {"model": "m", "messages": []}
    assert "gen-1764840000-AbCdEf123" in payload.response_text


async def test_a_payload_write_failure_keeps_the_usage(monkeypatch):
    calls = []

    class Db:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            calls.append("usage")

        def add(self, row):
            raise RuntimeError("payload table unavailable")

        async def commit(self):
            calls.append("commit")

    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", Db)
    await ai_usage.finish(
        uuid4(), httpx.Response(200, json={}), request_payload={"model": "m"}
    )
    assert calls == ["usage", "commit"]


async def test_model_client_sends_the_payload_and_key_to_finish(monkeypatch):
    key = AttributedKey("sk-teacher-private", uuid4(), "teacher")
    monkeypatch.setattr(ai_usage, "begin", AsyncMock(return_value=uuid4()))
    finish = AsyncMock()
    monkeypatch.setattr(ai_usage, "finish", finish)

    def handler(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": '{"a": 1}'}}
                ]
            },
        )

    await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
        name="dialogue_status",
        schema={},
        instructions="be kind",
        material="hello",
        model="test-model",
        api_key=key,
    )
    kwargs = finish.await_args.kwargs
    assert kwargs["secret"] == "sk-teacher-private"
    assert kwargs["request_payload"]["model"] == "test-model"
    assert "hello" in str(kwargs["request_payload"]["messages"])


async def test_delete_expired_payloads_uses_the_retention_window(monkeypatch):
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.execute.return_value = SimpleNamespace(rowcount=3)
    monkeypatch.setattr(ai_usage, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(ai_usage.settings, "AI_PAYLOAD_RETENTION_DAYS", 30)
    now = datetime(2026, 12, 31, tzinfo=UTC)

    assert await ai_usage.delete_expired_payloads(now) == 3
    params = db.execute.await_args.args[0].compile().params
    assert list(params.values()) == [datetime(2026, 12, 1, tzinfo=UTC)]
