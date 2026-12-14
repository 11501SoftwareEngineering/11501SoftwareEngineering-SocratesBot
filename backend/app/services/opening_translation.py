"""Cached display-only opening translation; original messages stay unchanged."""

import asyncio
import hashlib
import json
import logging

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.prompts import PromptStage, prompt_for
from app.core.redis import redis_client
from app.crud import message as message_crud
from app.services.model_client import ModelCallError, OpenAIChatClient
from app.services.teacher_ai_settings import course_api_key

logger = logging.getLogger(__name__)
SHARED_CACHE_SECONDS = 30 * 24 * 60 * 60
LOCK_SECONDS = 90
REQUEST_SECONDS = 50


def _valid(text: object) -> bool:
    return isinstance(text, str) and bool(text.strip()) and len(text) <= 8000


async def _shared(db, topic_id, cache_key: str, shared_key: str) -> str | None:
    cached = await redis_client.get(shared_key)
    if _valid(cached):
        return cached
    cached = await message_crud.find_opening_translation(db, topic_id, cache_key)
    await db.commit()
    if _valid(cached):
        await redis_client.set(shared_key, cached, ex=SHARED_CACHE_SECONDS)
        return cached
    return None


async def translated_opening(db, session, topic, source: str, language: str) -> str:
    source_language = topic.content_language or settings.DEFAULT_LANGUAGE_CODE
    if not source or source_language == language:
        return source
    prompt = prompt_for(PromptStage.OPENING_TRANSLATION)
    model_id = topic.model_id or settings.OPENAI_MODEL
    digest = hashlib.sha256(
        json.dumps(
            [source, source_language, language, prompt.version, model_id]
        ).encode()
    ).hexdigest()
    cache_key = f"opening_translation_{digest}"
    cached = (session.generation_meta or {}).get(cache_key)
    if _valid(cached):
        return cached
    session_id = session.id
    topic_id, course_id = topic.id, topic.course_id
    # Separate databases that happen to share one Redis instance.
    namespace = hashlib.sha256(
        settings.DATABASE_URL.get_secret_value().encode()
    ).hexdigest()
    shared_key = f"opening-translation:{namespace}:{course_id}:{topic_id}:{digest}"
    await db.commit()
    try:
        async with asyncio.timeout(REQUEST_SECONDS):
            cached = await _shared(db, topic_id, cache_key, shared_key)
            if cached is not None:
                return cached
            lock = redis_client.lock(
                f"{shared_key}:lock", timeout=LOCK_SECONDS, thread_local=False
            )
            if not await lock.acquire(blocking=False):
                # Followers never start a second inference, even if the leader fails.
                while await lock.locked():
                    cached = await redis_client.get(shared_key)
                    if _valid(cached):
                        return cached
                    await asyncio.sleep(0.1)
                cached = await _shared(db, topic_id, cache_key, shared_key)
                if cached is not None:
                    return cached
                raise HTTPException(503, "Opening translation temporarily unavailable")
            try:
                # Another worker may have completed between the first read and lock.
                cached = await _shared(db, topic_id, cache_key, shared_key)
                if cached is not None:
                    return cached
                text = await _generate(
                    db,
                    course_id,
                    source,
                    source_language,
                    language,
                    model_id,
                    prompt,
                    topic_id=topic_id,
                    session_id=session_id,
                )
                await message_crud.merge_session_meta(
                    db, session_id, **{cache_key: text}
                )
                await db.commit()
                await redis_client.set(shared_key, text, ex=SHARED_CACHE_SECONDS)
                return text
            finally:
                try:
                    await lock.release()
                except RedisError:
                    # The lease still expires; never release another owner's lock.
                    logger.warning("Opening translation lock release failed")
    except (RedisError, TimeoutError):
        raise HTTPException(
            503, "Opening translation temporarily unavailable"
        ) from None


async def _generate(
    db,
    course_id,
    source,
    source_language,
    language,
    model_id,
    prompt,
    *,
    topic_id=None,
    session_id=None,
):
    key = await course_api_key(db, course_id, topic_id=topic_id, session_id=session_id)
    await db.commit()
    try:
        raw = await OpenAIChatClient().complete_object(
            name="dialogue_opening_translation",
            schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {"translated_text": {"type": "string"}},
                "required": ["translated_text"],
            },
            instructions=prompt.instructions,
            material=json.dumps(
                {
                    "source_language": source_language,
                    "target_language": language,
                    "opening": source,
                },
                ensure_ascii=False,
            ),
            model=model_id,
            api_key=key,
            max_tokens=prompt.max_output_tokens,
        )
    except ModelCallError as exc:
        raise HTTPException(
            503 if exc.status_code in {429, 503} else 502, "Model call failed"
        ) from None
    text = raw.get("translated_text")
    if not _valid(text):
        raise HTTPException(502, "Model call failed")
    return text.strip()
