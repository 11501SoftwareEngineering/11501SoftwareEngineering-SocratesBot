"""Durable provider metering without secrets or estimated prices.

The ledger (``ai_usage_events``) holds no content. Each attempt's raw request
and response go to ``ai_usage_payloads``, redacted of credentials and deleted
after ``AI_PAYLOAD_RETENTION_DAYS`` by ``watch_payload_retention``.
"""

import asyncio
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.enums import AiUsageStage, AiUsageStatus
from app.models.ai_usage import AiUsageEvent, AiUsagePayload
from app.schemas.ai_usage import AiStageUsage, AiUsageResponse

logger = logging.getLogger("app.model")


# The most recent attempt row written in this context. Output checks that fail
# after the provider answered (truncation, refusal, schema) mark this row failed.
_last_event: ContextVar[UUID | None] = ContextVar("ai_usage_last_event", default=None)
# Every attempt row written in this context, for ``attach_topic``.
_context_events: ContextVar[tuple[UUID, ...]] = ContextVar(
    "ai_usage_context_events", default=()
)
_pending_marks: set[asyncio.Task] = set()

# A cancelled attempt (deadline or client disconnect) may be relabelled ``timeout``.
CANCELLED = "cancelled"
_FINISH_REASONS = frozenset({"stop", "length", "content_filter", "error", "tool_calls"})
_REQUEST_ID = re.compile(r"gen-[A-Za-z0-9_-]{1,180}")
_MODEL_NAME = re.compile(r"[A-Za-z0-9_./:-]{1,200}")
_PROVIDER_NAME = re.compile(r"[A-Za-z0-9 _.()/-]{1,100}")
_MAX_BIGINT = 2**63 - 1
# Characters of a provider response kept for the admin console.
MAX_RESPONSE_CHARS = 1_000_000
REDACTED = "[REDACTED]"
# A whole word starting with ``sk-`` and long enough to be a key, so ordinary
# words such as ``risk-free`` stay intact.
_SECRET_LIKE = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")
RETENTION_SWEEP_SECONDS = 3600


class AttributedKey(str):
    """Internal credential metadata. Only its string value goes to the provider."""

    def __new__(
        cls,
        value: str,
        teacher_id: UUID,
        source: str,
        course_id: UUID | None = None,
        *,
        topic_id: UUID | None = None,
        backups: tuple[str, ...] = (),
    ):
        obj = super().__new__(cls, value)
        obj.teacher_id = teacher_id
        obj.source = source
        obj.course_id = course_id
        # The activity the call serves, for the admin console.
        obj.topic_id = topic_id
        # The teacher's other keys, tried in order when this one is refused.
        obj.backups = backups
        return obj


class SystemKey(str):
    """Marks a call the project pays for. The system key pool supplies the key."""


SYSTEM_KEY = SystemKey("system")


def task_stage(name: str) -> str:
    if name.startswith("inquiry_"):
        return "setup"
    if name.startswith("dialogue_"):
        return "dialogue"
    if name in {"personal_report", "personal_report_translation"}:
        return "report"
    if name in {"class_summary", "summary_discussion"}:
        return "summary"
    raise ValueError("Unmapped AI task")


async def begin(key: str | None, task: str, model_id: str) -> UUID | None:
    # A new attempt: failures from here on must never land on an earlier row,
    # even if this one is unattributed or never gets its row.
    _last_event.set(None)
    if not isinstance(key, AttributedKey):
        return None
    async with AsyncSessionLocal() as db:
        row = AiUsageEvent(
            teacher_id=key.teacher_id,
            stage=task_stage(task),
            task=task,
            model_id=model_id,
            credential_source=key.source,
            course_id=getattr(key, "course_id", None),
            topic_id=getattr(key, "topic_id", None),
            status=AiUsageStatus.PENDING.value,
        )
        db.add(row)
        await db.commit()
        _last_event.set(row.id)
        _context_events.set((*_context_events.get(), row.id))
        return row.id


async def attach_topic(topic_id: UUID) -> None:
    """Link this context's attempts that have no topic yet to ``topic_id``.

    For calls made before their topic exists (creating an activity).
    """
    event_ids = _context_events.get()
    if not event_ids:
        return
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(AiUsageEvent)
                .where(AiUsageEvent.id.in_(event_ids), AiUsageEvent.topic_id.is_(None))
                .values(topic_id=topic_id)
            )
            await db.execute(
                update(AiUsagePayload)
                .where(
                    AiUsagePayload.event_id.in_(event_ids),
                    AiUsagePayload.topic_id.is_(None),
                )
                .values(topic_id=topic_id)
            )
            await db.commit()
    except Exception:
        logger.error("ai_usage_topic_unavailable topic_id=%s", topic_id)


def _configured_secrets() -> list[str]:
    from app.services.key_pool import parse_keys

    keys = parse_keys(settings.OPENROUTER_API_KEYS.get_secret_value())
    return sorted(keys, key=len, reverse=True)


def redact(text: str, secret: str | None = None) -> str:
    """Remove the attempt's key, every configured key and anything key-shaped."""
    for key in [secret, *_configured_secrets()]:
        if key:
            text = text.replace(key, REDACTED)
    return _SECRET_LIKE.sub(REDACTED, text)


def _redact_json(value, secret: str | None):
    # Redact string by string: replacing inside the serialized text could cut
    # through quotes or field names when a key is short or unusual.
    if isinstance(value, str):
        return redact(value, secret)
    if isinstance(value, dict):
        return {
            redact(str(k), secret): _redact_json(v, secret) for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_json(v, secret) for v in value]
    return value


def payload_fields(
    request_payload: dict,
    response: httpx.Response | None,
    *,
    secret: str | None = None,
) -> dict:
    """Redacted request body and (truncated) response body of one attempt."""
    request_json = _redact_json(request_payload, secret)
    if response is None:
        return {
            "request_json": request_json,
            "response_text": None,
            "response_truncated": False,
        }
    text = response.text
    return {
        "request_json": request_json,
        "response_text": redact(text[:MAX_RESPONSE_CHARS], secret),
        "response_truncated": len(text) > MAX_RESPONSE_CHARS,
    }


def usage_fields(response: httpx.Response | None) -> dict:
    fields = {"http_status": None if response is None else response.status_code}
    try:
        body = response.json() if response is not None else {}
        usage = body.get("usage", {}) if isinstance(body, dict) else {}
        if not isinstance(usage, dict):
            return fields
        for target, original in (
            ("input_tokens", "prompt_tokens"),
            ("output_tokens", "completion_tokens"),
            ("total_tokens", "total_tokens"),
        ):
            value = usage.get(original)
            if type(value) is int and 0 <= value <= 2**63 - 1:
                fields[target] = value
        value = usage.get("cost")
        if type(value) in (int, float, str):
            cost = Decimal(str(value))
            if cost.is_finite() and 0 <= cost < 100_000_000:
                fields["cost_usd"] = cost
    except (ValueError, TypeError, InvalidOperation):
        pass
    return fields


def _safe_text(value, pattern: re.Pattern[str]) -> str | None:
    if isinstance(value, str) and pattern.fullmatch(value) and "sk-" not in value:
        return value
    return None


def _count(value) -> int | None:
    return value if type(value) is int and 0 <= value <= _MAX_BIGINT else None


def response_metadata(body) -> dict:
    """Provider facts from an OpenRouter completion body, validated and content-free.

    Keys: ``provider_request_id``, ``actual_model``, ``provider_name``,
    ``finish_reason`` (unknown values become ``other``), ``reasoning_tokens``,
    ``cached_tokens`` and ``choice_error`` (an error inside a 200 response).
    """
    if not isinstance(body, dict):
        return {}
    choices = body.get("choices")
    choice = (
        choices[0]
        if isinstance(choices, list) and choices and isinstance(choices[0], dict)
        else {}
    )
    reason = choice.get("finish_reason")
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    completion = usage.get("completion_tokens_details")
    prompt = usage.get("prompt_tokens_details")
    return {
        "provider_request_id": _safe_text(body.get("id"), _REQUEST_ID),
        "actual_model": _safe_text(body.get("model"), _MODEL_NAME),
        "provider_name": _safe_text(body.get("provider"), _PROVIDER_NAME),
        "finish_reason": (
            None
            if reason is None
            else reason
            if isinstance(reason, str) and reason in _FINISH_REASONS
            else "other"
        ),
        "reasoning_tokens": _count(completion.get("reasoning_tokens"))
        if isinstance(completion, dict)
        else None,
        "cached_tokens": _count(prompt.get("cached_tokens"))
        if isinstance(prompt, dict)
        else None,
        "choice_error": bool(choice.get("error")) or bool(body.get("error")),
    }


def outcome_fields(response: httpx.Response | None, *, failure: str | None) -> dict:
    """Status, failure reason and provider metadata for a finished attempt."""
    if response is None:
        return {"status": AiUsageStatus.FAILED.value, "error_reason": failure}
    try:
        metadata = response_metadata(response.json())
    except ValueError:
        metadata = {}
    choice_error = metadata.pop("choice_error", False)
    fields = {**metadata, "status": AiUsageStatus.SUCCESS.value, "error_reason": None}
    if not 200 <= response.status_code < 300:
        reason = f"http_{response.status_code}"
    elif choice_error or metadata.get("finish_reason") == "error":
        reason = "provider_error"
    elif metadata.get("finish_reason") == "length":
        reason = "output_truncated"
    elif metadata.get("finish_reason") == "content_filter":
        reason = "content_filter"
    else:
        return fields
    return {**fields, "status": AiUsageStatus.FAILED.value, "error_reason": reason}


async def finish(
    event_id: UUID | None,
    response: httpx.Response | None,
    *,
    latency_ms: int | None = None,
    failure: str | None = None,
    request_payload: dict | None = None,
    secret: str | None = None,
) -> None:
    if event_id is None:
        return
    # A missing completion write leaves a durable unknown row, never false zeros.
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(AiUsageEvent)
                .where(AiUsageEvent.id == event_id)
                .values(
                    finished_at=datetime.now(UTC),
                    latency_ms=latency_ms,
                    **usage_fields(response),
                    **outcome_fields(response, failure=failure),
                )
            )
            await db.commit()
    except Exception:
        logger.error("ai_usage_completion_unavailable event_id=%s", event_id)
    if request_payload is not None:
        await _store_payload(event_id, request_payload, response, secret=secret)


async def _store_payload(
    event_id: UUID,
    request_payload: dict,
    response: httpx.Response | None,
    *,
    secret: str | None,
) -> None:
    # Separate from the ledger write: losing the payload never loses the usage.
    try:
        fields = payload_fields(request_payload, response, secret=secret)
        async with AsyncSessionLocal() as db:
            topic_id = await db.scalar(
                select(AiUsageEvent.topic_id).where(AiUsageEvent.id == event_id)
            )
            db.add(AiUsagePayload(event_id=event_id, topic_id=topic_id, **fields))
            await db.commit()
    except Exception:
        logger.error("ai_usage_payload_unavailable event_id=%s", event_id)


async def delete_expired_payloads(now: datetime | None = None) -> int:
    """Delete raw payloads older than ``AI_PAYLOAD_RETENTION_DAYS``."""
    cutoff = (now or datetime.now(UTC)) - timedelta(
        days=settings.AI_PAYLOAD_RETENTION_DAYS
    )
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(AiUsagePayload).where(AiUsagePayload.created_at < cutoff)
        )
        await db.commit()
    deleted = result.rowcount or 0
    if deleted:
        logger.info("ai_payload_retention_deleted count=%d", deleted)
    return deleted


async def watch_payload_retention() -> None:
    """Delete expired payloads at start and then every hour until cancelled."""
    while True:
        try:
            await delete_expired_payloads()
        except Exception as exc:
            logger.warning("ai_payload_retention_failed error=%s", type(exc).__name__)
        await asyncio.sleep(RETENTION_SWEEP_SECONDS)


async def mark_failed(event_id: UUID, reason: str) -> None:
    """Mark a finished attempt failed. The first concrete reason wins."""
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(AiUsageEvent)
                .where(
                    AiUsageEvent.id == event_id,
                    (AiUsageEvent.status != AiUsageStatus.FAILED.value)
                    | (AiUsageEvent.error_reason == CANCELLED),
                )
                .values(status=AiUsageStatus.FAILED.value, error_reason=reason)
            )
            await db.commit()
    except Exception:
        logger.error("ai_usage_failure_unavailable event_id=%s", event_id)


def _take_last_event() -> UUID | None:
    event_id = _last_event.get()
    _last_event.set(None)
    return event_id


async def fail_last(reason: str) -> None:
    """Mark this context's latest attempt failed (awaited by async callers)."""
    event_id = _take_last_event()
    if event_id is not None:
        await mark_failed(event_id, reason)


def flag_output_failure(reason: str) -> None:
    """Mark this context's latest attempt failed from synchronous code.

    Used where a provider answer is rejected (``ModelCallError(200)``, schema
    validation). The write runs in the background so the caller's error path is
    unchanged; it never raises.
    """
    event_id = _take_last_event()
    if event_id is None:
        return
    try:
        task = asyncio.get_running_loop().create_task(mark_failed(event_id, reason))
    except RuntimeError:
        return
    _pending_marks.add(task)
    task.add_done_callback(_pending_marks.discard)


def aggregate(rows, month: str) -> AiUsageResponse:
    def known_sum(selected, field):
        # Same rule as the admin console: only a successful call without a value
        # makes the sum unknown. Failed and still-running calls count as 0.
        if any(
            getattr(row, field) is None and row.status == AiUsageStatus.SUCCESS.value
            for row in selected
        ):
            return None
        return sum(getattr(row, field) or 0 for row in selected)

    def totals(selected):
        result = {"request_count": len(selected)}
        for field in ("input_tokens", "output_tokens", "total_tokens"):
            result[field] = known_sum(selected, field)
        cost = known_sum(selected, "cost_usd") if selected else None
        result["cost_usd"] = None if cost is None else float(cost)
        return result

    combined = totals(rows)
    return AiUsageResponse(
        month=month,
        **combined,
        cost_source="openrouter" if combined["cost_usd"] is not None else None,
        updated_at=max(
            (row.finished_at or row.started_at for row in rows), default=None
        ),
        by_stage=[
            AiStageUsage(
                stage=stage, **totals([row for row in rows if row.stage == stage.value])
            )
            for stage in AiUsageStage
        ],
    )


async def read_month(
    db: AsyncSession, teacher_id: UUID, *, now: datetime | None = None
) -> AiUsageResponse:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    rows = list(
        await db.scalars(
            select(AiUsageEvent).where(
                AiUsageEvent.teacher_id == teacher_id,
                AiUsageEvent.started_at >= start,
                AiUsageEvent.started_at < end,
            )
        )
    )
    return aggregate(rows, start.strftime("%Y-%m"))
