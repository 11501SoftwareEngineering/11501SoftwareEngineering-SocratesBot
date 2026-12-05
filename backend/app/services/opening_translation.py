"""Cached display-only opening translation; original messages stay unchanged."""

import hashlib
import json

from fastapi import HTTPException

from app.core.config import settings
from app.core.prompts import PromptStage, prompt_for
from app.crud import message as message_crud
from app.services.model_client import ModelCallError, OpenAIChatClient
from app.services.teacher_ai_settings import course_api_key


async def translated_opening(db, session, topic, source: str, language: str) -> str:
    source_language = topic.content_language or settings.DEFAULT_LANGUAGE_CODE
    if not source or source_language == language:
        return source
    prompt = prompt_for(PromptStage.OPENING_TRANSLATION)
    digest = hashlib.sha256(
        json.dumps([source, source_language, language, prompt.version]).encode()
    ).hexdigest()
    cache_key = f"opening_translation_{digest}"
    cached = (session.generation_meta or {}).get(cache_key)
    if isinstance(cached, str) and cached.strip():
        return cached
    session_id = session.id
    model_id = topic.model_id or settings.OPENAI_MODEL
    key = await course_api_key(db, topic.course_id)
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
    if not isinstance(text, str) or not text.strip() or len(text) > 8000:
        raise HTTPException(502, "Model call failed")
    text = text.strip()
    await message_crud.merge_session_meta(db, session_id, **{cache_key: text})
    await db.commit()
    return text
