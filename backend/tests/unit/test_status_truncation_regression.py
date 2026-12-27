"""Status replies at the output cap (502 regression) and a complete reply within budget."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.prompts import PromptStage, prompt_for
from app.services.dialogue import _model_http
from app.services.dialogue_progress import empty_progress, validate_progress
from app.services.dialogue_turn import StatusOut, _parse, catch_up_progress
from app.services.model_client import ModelCallError, _parse_completion, limits_for
from tests.conftest import messages_and_fields
from tests.unit.test_dialogue_turn import _topic


def _envelope(finish_reason: str, content: str, completion_tokens: int) -> dict:
    return {
        "choices": [{"finish_reason": finish_reason, "message": {"content": content}}],
        "usage": {"completion_tokens": completion_tokens},
    }


def truncated_response() -> dict:
    return _envelope("length", '{"progress": {"position": {"met": tr', 1000)


def complete_response() -> dict:
    progress = empty_progress()
    progress["position"] = {"met": True, "evidenceExchange": 1, "summary": "s"}
    progress["reason"] = {"met": True, "evidenceExchange": 1, "summary": "s"}
    progress["response"] = {"met": True, "evidenceExchange": 2, "summary": "s"}
    content = {"progress": progress, "status": "continue", "safetyLevel": "normal"}
    return _envelope("stop", json.dumps(content), 1017)


def test_truncated_1000_token_response_reproduces_backend_502():
    raw = truncated_response()
    assert raw["choices"][0]["finish_reason"] == "length"
    with pytest.raises(json.JSONDecodeError):
        json.loads(raw["choices"][0]["message"]["content"])
    with pytest.raises(ModelCallError) as caught:
        _parse_completion(httpx.Response(200, json=raw))
    assert caught.value.reason == "output_truncated"
    assert _model_http(caught.value).status_code == 502


def test_larger_budget_response_is_complete_and_evidence_valid():
    raw = complete_response()
    result = _parse(StatusOut, _parse_completion(httpx.Response(200, json=raw)))
    assert not validate_progress(result.progress.model_dump(by_alias=True), 2).issues
    cap = prompt_for(PromptStage.STATUS).max_output_tokens
    assert (
        1000
        < raw["usage"]["completion_tokens"]
        <= cap
        <= limits_for("dialogue_status").max_tokens
    )


@pytest.mark.anyio
async def test_catchup_uses_configured_output_reserve_and_identifies_path(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="app.ai")
    raw = _parse_completion(httpx.Response(200, json=complete_response()))
    client = type("Client", (), {"complete_object": AsyncMock(return_value=raw)})()
    from types import SimpleNamespace

    messages = [
        SimpleNamespace(sender="student", content="synthetic answer") for _ in range(2)
    ]
    prompt = prompt_for(PromptStage.STATUS)
    await catch_up_progress(
        client,
        prompt=prompt,
        topic=_topic(),
        messages=messages,
        model_id="openai/gpt-6-luna",
    )
    assert (
        client.complete_object.await_args.kwargs["max_tokens"]
        == prompt.max_output_tokens
    )
    assert "progress_catch_up_started" in messages_and_fields(caplog)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_larger_output_reserve_is_checked_before_dispatch(monkeypatch):
    from app.core.config import settings
    from app.services.dialogue_turn import STATUS_SCHEMA, _bounded_object
    from app.services.token_budget import ContextWindowExceeded, estimate_request_tokens

    prompt = prompt_for(PromptStage.STATUS)
    model = "openai/gpt-6-luna"
    material = "{}"
    input_tokens = estimate_request_tokens(
        model_id=model,
        instructions=prompt.instructions,
        material=material,
        schema=STATUS_SCHEMA,
    )
    monkeypatch.setattr(settings, "DIALOGUE_CONTEXT_TOKEN_BUDGET", input_tokens + 1000)
    client = type("Client", (), {"complete_object": AsyncMock()})()
    with pytest.raises(ContextWindowExceeded):
        await _bounded_object(
            client,
            name="dialogue_status",
            schema=STATUS_SCHEMA,
            instructions=prompt.instructions,
            material=material,
            model=model,
            max_tokens=prompt.max_output_tokens,
        )
    client.complete_object.assert_not_awaited()


@pytest.mark.anyio
async def test_status_retry_has_headroom_for_long_material(monkeypatch):
    from app.core.config import settings
    from app.services.dialogue_turn import _status_object

    budget = type(settings).model_fields["DIALOGUE_CONTEXT_TOKEN_BUDGET"].default
    monkeypatch.setattr(settings, "DIALOGUE_CONTEXT_TOKEN_BUDGET", budget)
    material = json.dumps(
        {
            "answer": "A student considers a different reason and responds to the challenge. "
            * 220
        }
    )
    completion = AsyncMock(
        side_effect=[
            ModelCallError(200, reason="output_truncated"),
            {"status": "ready"},
        ]
    )
    await _status_object(
        type("Client", (), {"complete_object": completion})(),
        prompt=prompt_for(PromptStage.STATUS),
        material=material,
        model_id="openai/gpt-6-luna",
        api_key=None,
    )
    assert completion.await_count == 2
    assert (
        completion.await_args.kwargs["max_tokens"]
        == limits_for("dialogue_status").max_tokens
    )
