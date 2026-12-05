from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import dialogue
from app.services import opening_translation as service

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def objects():
    return (
        AsyncMock(),
        SimpleNamespace(id=uuid4(), generation_meta={}),
        SimpleNamespace(
            course_id=uuid4(),
            content_language="zh-TW",
            model_id="openai/gpt-6-luna",
            opening_message="你會如何選擇?",
        ),
    )


async def test_original_language_does_not_call_model(monkeypatch):
    db, session, topic = objects()
    model = AsyncMock()
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    assert (
        await service.translated_opening(
            db, session, topic, topic.opening_message, "zh-TW"
        )
        == topic.opening_message
    )
    model.assert_not_awaited()
    db.commit.assert_not_awaited()


async def test_translation_preserves_original_and_caches_by_source_language_and_version(
    monkeypatch,
):
    db, session, topic = objects()
    model = AsyncMock(return_value={"translated_text": "What would you choose?"})
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    key_lookup = AsyncMock(return_value="test-course-key")
    monkeypatch.setattr(service, "course_api_key", key_lookup)

    async def merge(_db, ident, **entries):
        assert ident == session.id
        session.generation_meta.update(entries)

    monkeypatch.setattr(service.message_crud, "merge_session_meta", merge)
    session.generation_meta["progress"] = {"goal": False}
    first = await service.translated_opening(
        db, session, topic, topic.opening_message, "en"
    )
    assert first == "What would you choose?"
    assert (
        await service.translated_opening(
            db, session, topic, topic.opening_message, "en"
        )
        == first
    )
    model.assert_awaited_once()
    key_lookup.assert_awaited_once_with(db, topic.course_id)
    assert topic.opening_message == "你會如何選擇?"
    assert session.generation_meta["progress"] == {"goal": False}
    await service.translated_opening(db, session, topic, topic.opening_message, "es")
    assert model.await_count == 2
    await service.translated_opening(db, session, topic, "不同的開場", "en")
    assert model.await_count == 3


@pytest.mark.parametrize("value", ["", None, 123, "x" * 8001])
async def test_invalid_translation_is_not_saved(monkeypatch, value):
    db, session, topic = objects()
    monkeypatch.setattr(service, "course_api_key", AsyncMock(return_value="test-key"))
    monkeypatch.setattr(
        service.OpenAIChatClient,
        "complete_object",
        AsyncMock(return_value={"translated_text": value}),
    )
    merge = AsyncMock()
    monkeypatch.setattr(service.message_crud, "merge_session_meta", merge)
    with pytest.raises(HTTPException) as error:
        await service.translated_opening(
            db, session, topic, topic.opening_message, "en"
        )
    assert error.value.status_code == 502
    merge.assert_not_awaited()


async def test_history_only_changes_opening_display_and_checks_owner_first(monkeypatch):
    db, session, topic = objects()
    response = SimpleNamespace(
        messages=[
            SimpleNamespace(content=topic.opening_message),
            SimpleNamespace(content="學生原話"),
        ]
    )
    monkeypatch.setattr(
        dialogue, "_owned", AsyncMock(return_value=(session, topic, []))
    )
    monkeypatch.setattr(dialogue, "_history", lambda *_: response)
    translate = AsyncMock(return_value="Translated opening")
    monkeypatch.setattr(service, "translated_opening", translate)
    result = await dialogue.read_history(
        db, user_id=uuid4(), session_id=session.id, language="en"
    )
    assert result.messages[0].content == "Translated opening"
    assert result.messages[1].content == "學生原話"
    monkeypatch.setattr(dialogue, "_owned", AsyncMock(side_effect=HTTPException(404)))
    translate.reset_mock()
    with pytest.raises(HTTPException):
        await dialogue.read_history(
            db, user_id=uuid4(), session_id=session.id, language="en"
        )
    translate.assert_not_awaited()
