import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError

from app.services import dialogue
from app.services import opening_translation as service

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.locks = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, **kwargs):
        self.values[key] = value

    def lock(self, key, **kwargs):
        return self.locks.setdefault(key, FakeLock())


class FakeLock:
    def __init__(self):
        self.held = False
        self.contended = asyncio.Event()

    async def acquire(self, **kwargs):
        if self.held:
            self.contended.set()
            return False
        self.held = True
        return True

    async def locked(self):
        return self.held

    async def release(self):
        self.held = False


@pytest.fixture(autouse=True)
def shared_cache(monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(service, "redis_client", redis)
    monkeypatch.setattr(
        service.message_crud, "find_opening_translation", AsyncMock(return_value=None)
    )
    return redis


def objects():
    return (
        AsyncMock(),
        SimpleNamespace(id=uuid4(), generation_meta={}),
        SimpleNamespace(
            id=uuid4(),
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
    key_lookup.assert_awaited_once_with(
        db, topic.course_id, topic_id=topic.id, session_id=session.id
    )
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


async def test_concurrent_students_and_workers_share_one_inference(
    monkeypatch, shared_cache
):
    db, session, topic = objects()
    other_session = SimpleNamespace(id=uuid4(), generation_meta={})
    entered, finish = asyncio.Event(), asyncio.Event()

    async def complete(**kwargs):
        entered.set()
        await finish.wait()
        return {"translated_text": "What would you choose?"}

    model = AsyncMock(side_effect=complete)
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    monkeypatch.setattr(service, "course_api_key", AsyncMock(return_value="test-key"))
    save = AsyncMock()
    monkeypatch.setattr(service.message_crud, "merge_session_meta", save)
    leader = asyncio.create_task(
        service.translated_opening(db, session, topic, "開場", "en")
    )
    await entered.wait()
    follower = asyncio.create_task(
        service.translated_opening(AsyncMock(), other_session, topic, "開場", "en")
    )
    await asyncio.sleep(0)
    finish.set()
    assert await asyncio.gather(leader, follower) == ["What would you choose?"] * 2
    model.assert_awaited_once()
    save.assert_awaited_once()
    # A later student's Session also reuses the topic cache.
    assert (
        await service.translated_opening(
            AsyncMock(), other_session, topic, "開場", "en"
        )
        == "What would you choose?"
    )
    model.assert_awaited_once()


async def test_durable_translation_restores_redis_without_model(
    monkeypatch, shared_cache
):
    db, session, topic = objects()
    monkeypatch.setattr(
        service.message_crud,
        "find_opening_translation",
        AsyncMock(return_value="Saved translation"),
    )
    model = AsyncMock()
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    assert (
        await service.translated_opening(db, session, topic, "開場", "en")
        == "Saved translation"
    )
    assert list(shared_cache.values.values()) == ["Saved translation"]
    model.assert_not_awaited()


async def test_redis_failure_never_falls_back_to_unlocked_inference(monkeypatch):
    db, session, topic = objects()
    monkeypatch.setattr(
        service.redis_client, "get", AsyncMock(side_effect=RedisConnectionError())
    )
    model = AsyncMock()
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    with pytest.raises(HTTPException) as error:
        await service.translated_opening(db, session, topic, "開場", "en")
    assert error.value.status_code == 503
    model.assert_not_awaited()


async def test_timeout_releases_lock_and_does_not_save_partial_result(
    monkeypatch, shared_cache
):
    db, session, topic = objects()
    monkeypatch.setattr(service, "REQUEST_SECONDS", 0.01)
    monkeypatch.setattr(service, "course_api_key", AsyncMock(return_value="test-key"))

    async def complete(**kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(
        service.OpenAIChatClient, "complete_object", AsyncMock(side_effect=complete)
    )
    save = AsyncMock()
    monkeypatch.setattr(service.message_crud, "merge_session_meta", save)
    with pytest.raises(HTTPException) as error:
        await service.translated_opening(db, session, topic, "開場", "en")
    assert error.value.status_code == 503
    assert not shared_cache.values
    assert all(not lock.held for lock in shared_cache.locks.values())
    save.assert_not_awaited()


async def test_failed_leader_does_not_trigger_inference_in_waiters(
    monkeypatch, shared_cache
):
    db, session, topic = objects()
    entered, finish = asyncio.Event(), asyncio.Event()

    async def complete(**kwargs):
        entered.set()
        await finish.wait()
        raise service.ModelCallError(503)

    model = AsyncMock(side_effect=complete)
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    monkeypatch.setattr(service, "course_api_key", AsyncMock(return_value="test-key"))
    leader = asyncio.create_task(
        service.translated_opening(db, session, topic, "開場", "en")
    )
    await entered.wait()
    follower = asyncio.create_task(
        service.translated_opening(AsyncMock(), session, topic, "開場", "en")
    )
    await next(iter(shared_cache.locks.values())).contended.wait()
    finish.set()
    results = await asyncio.gather(leader, follower, return_exceptions=True)
    assert all(
        isinstance(error, HTTPException) and error.status_code == 503
        for error in results
    )
    model.assert_awaited_once()


async def test_topics_and_models_do_not_share_translations(monkeypatch):
    db, session, topic = objects()
    model = AsyncMock(return_value={"translated_text": "Translation"})
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    monkeypatch.setattr(service, "course_api_key", AsyncMock(return_value="test-key"))
    monkeypatch.setattr(service.message_crud, "merge_session_meta", AsyncMock())
    await service.translated_opening(db, session, topic, "開場", "en")
    topic.id = uuid4()
    await service.translated_opening(db, session, topic, "開場", "en")
    topic.model_id = "different-model"
    await service.translated_opening(db, session, topic, "開場", "en")
    assert model.await_count == 3
