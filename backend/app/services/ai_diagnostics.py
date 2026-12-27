"""Content-free correlated AI events; opt-in, redacted development responses."""

import json
import logging
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from hashlib import sha256
from logging.handlers import RotatingFileHandler
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.trace import SpanKind

from app.core.config import BACKEND_DIR, settings
from app.core.telemetry import LOG_RECORD_FIELDS, current_trace_id

logger = logging.getLogger("app.ai")
_tracer = trace.get_tracer(__name__)
_context = ContextVar("ai_diagnostic_context", default=None)
_last_call = ContextVar("ai_last_call", default=None)
TRACE_DIR = BACKEND_DIR / ".local" / "ai-traces"

FAILURE_EVENTS = frozenset(
    {
        "call_failed",
        "evidence_validation_failed",
        "job_failed",
        "job_validation_failed",
        "server_key_pool_exhausted",
        "status_truncation_retry_blocked",
        "validation_failed",
    }
)

_RESPONSE_SPAN_ATTRIBUTES = {
    "actual_model": "gen_ai.response.model",
    "provider_request_id": "gen_ai.response.id",
    "prompt_tokens": "gen_ai.usage.input_tokens",
    "completion_tokens": "gen_ai.usage.output_tokens",
}


@contextmanager
def scope(**fields):
    token = _context.set({**(_context.get() or {}), **fields})
    last_token = _last_call.set(None)
    try:
        yield
    finally:
        _last_call.reset(last_token)
        _context.reset(token)


@contextmanager
def model_call(task, model, payload, instructions):
    from app.core.prompts import PROMPTS
    from app.services.model_client import ModelCallError

    fields = {"call_id": uuid4().hex, "task": task, "model": model}
    with _tracer.start_as_current_span(
        f"chat {model}",
        kind=SpanKind.CLIENT,
        attributes={
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "openrouter",
            "gen_ai.request.model": model,
            "gen_ai.request.max_tokens": payload["max_tokens"],
            "squicrates.ai.task": task,
            "squicrates.ai.call_id": fields["call_id"],
        },
    ) as span:
        _last_call.set(fields)
        version = next(
            (p.version for p in PROMPTS.values() if p.instructions == instructions),
            "custom",
        )
        emit(
            "call_started",
            **fields,
            max_output_tokens=payload["max_tokens"],
            prompt_version=version,
            prompt_sha256=sha256(instructions.encode()).hexdigest(),
            schema_sha256=sha256(
                json.dumps(payload["response_format"], sort_keys=True).encode()
            ).hexdigest(),
            request_bytes=len(json.dumps(payload, ensure_ascii=False).encode()),
        )
        try:
            yield
        except ModelCallError as exc:
            span.set_attribute("error.type", exc.reason)
            raise


def emit(event, **fields):
    record = {
        "event": event,
        **(_context.get() or {}),
        **(_last_call.get() or {}),
        **fields,
    }
    logger.log(
        logging.WARNING if event in FAILURE_EVENTS else logging.INFO,
        "ai_event %s",
        event,
        extra={
            f"ai_{k}" if k in LOG_RECORD_FIELDS else k: v for k, v in record.items()
        },
    )


def validation_failure(schema, exc):
    errors = []
    for issue in exc.errors(
        include_input=False, include_context=False, include_url=False
    )[:12]:
        # An extra key can itself contain arbitrary student/provider text.
        location = (
            ["extra_field"]
            if issue["type"] == "extra_forbidden"
            else list(issue["loc"])
        )
        errors.append({"location": location, "type": issue["type"]})
    emit("validation_failed", reason="schema_validation", schema=schema, errors=errors)
    from app.services.ai_usage import flag_output_failure

    flag_output_failure("schema_validation")


def response_received(response, *, attempt, elapsed_ms, event_id, secret):
    metadata = {
        "http_status": response.status_code,
        "attempt": attempt,
        "elapsed_ms": elapsed_ms,
        "response_bytes": len(response.content),
        "usage_event_id": str(event_id) if event_id else None,
    }
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        from app.services.ai_usage import response_metadata

        # Same validation as the durable usage row, so log and table agree.
        facts = response_metadata(body)
        for name in (
            "provider_request_id",
            "actual_model",
            "provider_name",
            "reasoning_tokens",
            "cached_tokens",
        ):
            if facts[name] is not None:
                metadata[name] = facts[name]
        metadata["finish_reason"] = facts["finish_reason"]
        choices = body.get("choices")
        choice = (
            choices[0]
            if isinstance(choices, list) and choices and isinstance(choices[0], dict)
            else {}
        )
        message = choice.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        metadata["content_chars"] = len(content) if isinstance(content, str) else None
        usage = body.get("usage")
        if isinstance(usage, dict):
            for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
                value = usage.get(name)
                if type(value) is int and value >= 0:
                    metadata[name] = value
        metadata["provider_error_present"] = bool(body.get("error"))
    call_span = trace.get_current_span()
    call_span.set_attributes(
        {
            attribute: metadata[name]
            for name, attribute in _RESPONSE_SPAN_ATTRIBUTES.items()
            if metadata.get(name) is not None
        }
    )
    if metadata.get("finish_reason"):
        call_span.set_attribute(
            "gen_ai.response.finish_reasons", [metadata["finish_reason"]]
        )
    from app.services.ai_usage import usage_fields

    charge = usage_fields(response).get("cost_usd")
    metadata["cost_usd"] = str(charge) if charge is not None else None
    emit("provider_response", **metadata)
    write_trace(response, metadata, secret)


class _TraceHandler(RotatingFileHandler):
    def handleError(self, record):
        logger.warning("ai_trace_write_failed")


def write_trace(response, metadata, secret):
    if not settings.AI_TRACE_ENABLED or settings.APP_ENV != "development":
        return
    try:
        # Raw responses only: no input messages, headers, credentials or reasoning text.
        raw = response.text[:131072]
        try:
            body = json.loads(raw)
        except ValueError:
            body = {"raw_text_prefix": raw, "truncated": len(response.text) > 131072}

        def redact(value):
            if isinstance(value, dict):
                return {
                    redact(key): (
                        "[REDACTED]"
                        if key.lower()
                        in {
                            "authorization",
                            "api_key",
                            "apikey",
                            "password",
                            "token",
                            "refresh_token",
                            "access_token",
                            "cookie",
                            "reasoning",
                            "reasoning_content",
                            "reasoning_details",
                        }
                        else redact(item)
                    )
                    for key, item in value.items()
                }
            if isinstance(value, list):
                return [redact(item) for item in value]
            if isinstance(value, str):
                value = value.replace(secret, "[REDACTED]") if secret else value
                from app.services.key_pool import parse_keys

                secrets = parse_keys(settings.OPENAI_API_KEYS.get_secret_value())
                secrets += (settings.OPENAI_API_KEY.get_secret_value(),)
                for configured_key in sorted(secrets, key=len, reverse=True):
                    if configured_key:
                        value = value.replace(configured_key, "[REDACTED]")
                return re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", value)
            return value

        record = {
            "event": "raw_provider_response",
            "trace_id": current_trace_id(),
            **(_context.get() or {}),
            **(_last_call.get() or {}),
            **metadata,
            "response": redact(body),
        }
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        handler = _TraceHandler(
            TRACE_DIR / f"ai-responses-{os.getpid()}.jsonl",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        try:
            handler.emit(
                logging.makeLogRecord(
                    {
                        "msg": json.dumps(record, ensure_ascii=False),
                        "levelno": logging.INFO,
                        "levelname": "INFO",
                    }
                )
            )
        finally:
            handler.close()
    except Exception:
        logger.warning("ai_trace_write_failed")


def job_scope(kind):
    def decorate(function):
        @wraps(function)
        async def wrapped(attempt_id):
            with (
                _tracer.start_as_current_span(
                    f"{kind} job",
                    attributes={
                        "squicrates.job.id": str(attempt_id),
                        "squicrates.job.kind": kind,
                    },
                ),
                scope(job_id=str(attempt_id), job_kind=kind),
            ):
                return await function(attempt_id)

        return wrapped

    return decorate
