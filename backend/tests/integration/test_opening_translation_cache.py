"""Real PostgreSQL/Redis checks; model responses are always mocked."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import engine
from app.crud import message as message_crud
from app.services import opening_translation as service

pytestmark = pytest.mark.integration


def test_durable_cache_is_scoped_to_topic_and_preserves_progress():
    async def run():
        await engine.dispose()
        topic_id, session_id = uuid4(), uuid4()
        async with engine.begin() as conn:
            # Shadow only this connection's sessions table; never change real users.
            await conn.execute(
                text("""
                CREATE TEMP TABLE sessions (
                    id uuid PRIMARY KEY, topic_id uuid, generation_meta jsonb,
                    updated_at timestamptz DEFAULT now()
                ) ON COMMIT DROP
            """)
            )
            await conn.execute(
                text("""
                    INSERT INTO pg_temp.sessions (id, topic_id, generation_meta)
                    VALUES (:id, :topic, CAST(:meta AS jsonb))
                """),
                {
                    "id": session_id,
                    "topic": topic_id,
                    "meta": '{"progress":{"goal":false}}',
                },
            )
            async with AsyncSession(bind=conn) as db:
                await message_crud.merge_session_meta(
                    db, session_id, opening_translation_test="Translated opening"
                )
                assert (
                    await message_crud.find_opening_translation(
                        db, topic_id, "opening_translation_test"
                    )
                    == "Translated opening"
                )
                assert (
                    await message_crud.find_opening_translation(
                        db, uuid4(), "opening_translation_test"
                    )
                    is None
                )
                assert await db.scalar(
                    text("SELECT generation_meta->'progress' FROM pg_temp.sessions")
                ) == {"goal": False}
        await engine.dispose()

    asyncio.run(run())


def test_independent_redis_clients_share_one_model_call(monkeypatch):
    async def run():
        clients = [
            Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True)
            for _ in range(2)
        ]
        topic = SimpleNamespace(
            id=uuid4(),
            course_id=uuid4(),
            content_language="zh-TW",
            model_id="test-model",
        )
        entered, finish, contended = asyncio.Event(), asyncio.Event(), asyncio.Event()

        class Cache:
            index = 0
            get = clients[0].get
            set = clients[0].set

            def lock(self, *args, **kwargs):
                lock = clients[self.index % 2].lock(*args, **kwargs)
                self.index += 1
                acquire = lock.acquire

                async def tracked_acquire(**options):
                    acquired = await acquire(**options)
                    if not acquired:
                        contended.set()
                    return acquired

                lock.acquire = tracked_acquire
                return lock

        async def complete(**kwargs):
            entered.set()
            await finish.wait()
            return {"translated_text": "Shared translation"}

        model = AsyncMock(side_effect=complete)
        monkeypatch.setattr(service, "redis_client", Cache())
        monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
        monkeypatch.setattr(
            service, "course_api_key", AsyncMock(return_value="mock-only-key")
        )
        monkeypatch.setattr(
            message_crud, "find_opening_translation", AsyncMock(return_value=None)
        )
        monkeypatch.setattr(message_crud, "merge_session_meta", AsyncMock())
        tasks = []
        try:
            async with asyncio.timeout(10):
                session = SimpleNamespace(id=uuid4(), generation_meta={})
                tasks.append(
                    asyncio.create_task(
                        service.translated_opening(
                            AsyncMock(), session, topic, "Opening", "en"
                        )
                    )
                )
                await entered.wait()
                other = SimpleNamespace(id=uuid4(), generation_meta={})
                tasks.append(
                    asyncio.create_task(
                        service.translated_opening(
                            AsyncMock(), other, topic, "Opening", "en"
                        )
                    )
                )
                await contended.wait()
                finish.set()
                assert await asyncio.gather(*tasks) == ["Shared translation"] * 2
                model.assert_awaited_once()
        finally:
            finish.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            keys = [
                key
                async for key in clients[0].scan_iter(
                    match=f"opening-translation:*:{topic.id}:*"
                )
            ]
            if keys:
                await clients[0].delete(*keys)
            await asyncio.gather(*(client.aclose() for client in clients))

    asyncio.run(run())
