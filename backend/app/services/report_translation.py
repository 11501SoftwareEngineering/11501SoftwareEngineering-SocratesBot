"""Translate explanatory display fields without changing report evidence or state."""

import asyncio
import hashlib
import json
import logging
from copy import deepcopy

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.prompts import PromptStage, prompt_for
from app.core.redis import redis_client
from app.crud import report as report_crud
from app.services.model_client import ModelCallError, OpenAIChatClient
from app.services.teacher_ai_settings import course_api_key

logger = logging.getLogger(__name__)
REQUEST_SECONDS = 50


def text_slots(body: dict) -> dict:
    """Explicit allowlist: never translate transcript questions, evidence or enums."""
    slots = {}

    def add(path, value):
        if isinstance(value, str) and value.strip():
            slots[path] = value

    for key in (
        "viewpoint_summary",
        "final_viewpoint",
        "viewpoint_status",
        "strongest_reason",
        "revision_or_defense",
        "focus_connection",
        "other_perspectives",
        "limitations",
    ):
        add((key,), body.get(key))
    for key in ("reasons", "open_questions"):
        for i, value in enumerate(body.get(key) or []):
            add((key, i), value)
    for key, fields in (
        ("challenges", ("challenge",)),
        ("timeline", ("viewpoint_before", "viewpoint_after", "change_type")),
    ):
        for i, row in enumerate(body.get(key) or []):
            for field in fields:
                add((key, i, field), row.get(field))
    return slots


def _valid(value, ids):
    return (
        isinstance(value, dict)
        and value.keys() == ids.keys()
        and all(
            isinstance(v, str) and v.strip() and len(v) <= 8000 for v in value.values()
        )
        and sum(map(len, value.values())) <= 40000
    )


def _apply(body, paths, translated):
    result = deepcopy(body)
    for ident, path in paths.items():
        parent = result
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = translated[ident]
    return result


async def translated_report(db, attempt, topic, body: dict, language: str) -> dict:
    metadata = getattr(attempt, "generation_meta", None) or {}
    source = metadata.get("report_source") or {}
    source_language = (
        source.get("material", {}).get("interfaceLanguage")
        or getattr(topic, "content_language", None)
        or settings.DEFAULT_LANGUAGE_CODE
    )
    if language == source_language:
        return body
    slots = text_slots(body)
    if not slots:
        return body
    paths = {f"s{i}": path for i, path in enumerate(slots)}
    texts = {ident: slots[path] for ident, path in paths.items()}
    if sum(map(len, texts.values())) > 20000:
        raise HTTPException(413, "Report translation exceeds text budget")
    prompt = prompt_for(PromptStage.REPORT_TRANSLATION)
    model_id = (
        source.get("model_id")
        or getattr(topic, "model_id", None)
        or settings.OPENAI_MODEL
    )
    digest = hashlib.sha256(
        json.dumps(
            [body, source_language, language, model_id, prompt.version], sort_keys=True
        ).encode()
    ).hexdigest()
    cache_key = f"report_translation_{digest}"
    cached = metadata.get(cache_key)
    if _valid(cached, texts):
        return _apply(body, paths, cached)
    attempt_id, course_id = attempt.id, topic.course_id
    topic_id, session_id = topic.id, attempt.session_id
    namespace = hashlib.sha256(
        settings.DATABASE_URL.get_secret_value().encode()
    ).hexdigest()
    lock = redis_client.lock(
        f"report-translation:{namespace}:{attempt_id}:{digest}",
        timeout=90,
        thread_local=False,
    )
    await db.commit()

    async def cached_result():
        value = await report_crud.read_translation(db, attempt_id, cache_key)
        await db.commit()
        return value if _valid(value, texts) else None

    try:
        async with asyncio.timeout(REQUEST_SECONDS):
            cached = await cached_result()
            if cached is not None:
                return _apply(body, paths, cached)
            if not await lock.acquire(blocking=False):
                while await lock.locked():
                    cached = await cached_result()
                    if cached is not None:
                        return _apply(body, paths, cached)
                    await asyncio.sleep(0.2)
                cached = await cached_result()
                if cached is not None:
                    return _apply(body, paths, cached)
                raise HTTPException(503, "Report translation temporarily unavailable")
            try:
                cached = await cached_result()
                if cached is None:
                    key = await course_api_key(
                        db, course_id, topic_id=topic_id, session_id=session_id
                    )
                    await db.commit()
                    cached = await OpenAIChatClient().complete_object(
                        name="personal_report_translation",
                        schema={
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                ident: {"type": "string"} for ident in texts
                            },
                            "required": list(texts),
                        },
                        instructions=prompt.instructions,
                        material=json.dumps(
                            {
                                "source_language": source_language,
                                "target_language": language,
                                "texts": texts,
                            },
                            ensure_ascii=False,
                        ),
                        model=model_id,
                        api_key=key,
                        max_tokens=prompt.max_output_tokens,
                    )
                    if not _valid(cached, texts):
                        raise HTTPException(502, "Invalid report translation")
                    await report_crud.save_translation(
                        db, attempt_id, cache_key, cached
                    )
                    await db.commit()
                return _apply(body, paths, cached)
            finally:
                try:
                    await lock.release()
                except RedisError:
                    logger.warning("Report translation lock release failed")
    except ModelCallError as exc:
        raise HTTPException(
            503 if exc.status_code in {429, 503} else 502, "Report translation failed"
        ) from None
    except (RedisError, TimeoutError):
        raise HTTPException(503, "Report translation temporarily unavailable") from None
