import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError

from app.services import report_translation as service
from app.services import reports
from app.services.ai_usage import task_stage

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Lock:
    def __init__(self):
        self.held = False
        self.waiter = asyncio.Event()

    async def acquire(self, **kwargs):
        if self.held:
            self.waiter.set()
            return False
        self.held = True
        return True

    async def locked(self):
        return self.held

    async def release(self):
        self.held = False


@pytest.fixture
def setup(monkeypatch):
    cache, locks = {}, {}
    redis = SimpleNamespace(lock=lambda name, **kwargs: locks.setdefault(name, Lock()))
    monkeypatch.setattr(service, "redis_client", redis)

    async def read(db, ident, key):
        return cache.get((ident, key))

    async def save(db, ident, key, value):
        cache[ident, key] = value

    monkeypatch.setattr(service.report_crud, "read_translation", read)
    monkeypatch.setattr(
        service.report_crud, "save_translation", AsyncMock(side_effect=save)
    )
    monkeypatch.setattr(
        service, "course_api_key", AsyncMock(return_value="mock-only-key")
    )

    async def complete(**kwargs):
        texts = json.loads(kwargs["material"])["texts"]
        return {key: f"English {i}" for i, key in enumerate(texts)}

    model = AsyncMock(side_effect=complete)
    monkeypatch.setattr(service.OpenAIChatClient, "complete_object", model)
    attempt = SimpleNamespace(
        id=uuid4(),
        session_id=uuid4(),
        generation_meta={
            "report_source": {
                "material": {"interfaceLanguage": "zh-TW"},
                "model_id": "original-model",
            }
        },
    )
    topic = SimpleNamespace(
        id=uuid4(), content_language="en", model_id="changed-model", course_id=uuid4()
    )
    body = {
        "viewpoint_summary": "學生認為應該保留教師判斷。",
        "final_viewpoint": "AI 應輔助教師。",
        "evidence_status": "partial",
        "reasons": ["需要追問理由"],
        "challenges": [{"challenge": "教師不在時如何處理?", "responded": False}],
        "timeline": [
            {
                "turn": 1,
                "question": "老師原本問題",
                "evidence": "學生原話",
                "evidence_reference": {
                    "message_id": "original-id",
                    "turn": 1,
                    "quote": "學生原話",
                },
                "viewpoint_before": "原來觀點",
                "viewpoint_after": "修正觀點",
                "change_type": "修正",
                "attribution": "explicit",
            }
        ],
    }
    return SimpleNamespace(
        db=AsyncMock(),
        attempt=attempt,
        topic=topic,
        body=body,
        model=model,
        cache=cache,
        locks=locks,
        redis=redis,
    )


async def test_translates_only_explanation_and_preserves_original_report(setup):
    old = deepcopy(setup.body)
    result = await service.translated_report(
        setup.db, setup.attempt, setup.topic, setup.body, "en"
    )
    assert result["viewpoint_summary"].startswith("English")
    assert result["reasons"][0].startswith("English")
    assert result["challenges"][0]["challenge"].startswith("English")
    assert result["challenges"][0]["responded"] is False
    assert result["evidence_status"] == "partial"
    for key in ("turn", "question", "evidence", "evidence_reference", "attribution"):
        assert result["timeline"][0][key] == old["timeline"][0][key]
    assert setup.body == old
    assert (
        setup.attempt.generation_meta["report_source"]["material"]["interfaceLanguage"]
        == "zh-TW"
    )
    assert setup.model.call_args.kwargs["model"] == "original-model"
    assert "學生原話" not in setup.model.call_args.kwargs["material"]
    assert task_stage("personal_report_translation") == "report"


async def test_repeated_read_uses_durable_cache_and_language_change_has_separate_cache(
    setup,
):
    first = await service.translated_report(
        setup.db, setup.attempt, setup.topic, setup.body, "en"
    )
    second = await service.translated_report(
        setup.db, setup.attempt, setup.topic, setup.body, "en"
    )
    assert first == second
    setup.model.assert_awaited_once()
    await service.translated_report(
        setup.db, setup.attempt, setup.topic, setup.body, "es"
    )
    assert setup.model.await_count == 2
    setup.body["viewpoint_summary"] = "報告內容已變更"
    await service.translated_report(
        setup.db, setup.attempt, setup.topic, setup.body, "en"
    )
    assert setup.model.await_count == 3


async def test_original_language_and_empty_text_do_not_call_model(setup):
    assert (
        await service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "zh-TW"
        )
        == setup.body
    )
    assert await service.translated_report(
        setup.db, setup.attempt, setup.topic, {"evidence_status": "partial"}, "en"
    ) == {"evidence_status": "partial"}
    setup.model.assert_not_awaited()


@pytest.mark.parametrize(
    "invalid", [{}, {"s0": ""}, {"s0": 123}, {"evidence_status": "sufficient"}]
)
async def test_invalid_or_structurally_changed_translation_not_saved(setup, invalid):
    setup.model.side_effect = None
    setup.model.return_value = invalid
    with pytest.raises(HTTPException) as error:
        await service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "en"
        )
    assert error.value.status_code == 502
    assert not setup.cache
    assert all(not lock.held for lock in setup.locks.values())


async def test_two_concurrent_reads_call_model_once(setup):
    entered, finish = asyncio.Event(), asyncio.Event()
    original = setup.model.side_effect

    async def complete(**kwargs):
        entered.set()
        await finish.wait()
        return await original(**kwargs)

    setup.model.side_effect = complete
    leader = asyncio.create_task(
        service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "en"
        )
    )
    await entered.wait()
    follower = asyncio.create_task(
        service.translated_report(
            AsyncMock(), setup.attempt, setup.topic, setup.body, "en"
        )
    )
    await next(iter(setup.locks.values())).waiter.wait()
    finish.set()
    first, second = await asyncio.gather(leader, follower)
    assert first == second
    setup.model.assert_awaited_once()


async def test_redis_failure_never_calls_unlocked_model(setup, monkeypatch):
    lock = Lock()
    lock.acquire = AsyncMock(side_effect=RedisConnectionError())
    monkeypatch.setattr(setup.redis, "lock", lambda *args, **kwargs: lock)
    with pytest.raises(HTTPException) as error:
        await service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "en"
        )
    assert error.value.status_code == 503
    setup.model.assert_not_awaited()


async def test_classmate_cannot_trigger_report_translation(monkeypatch):
    monkeypatch.setattr(
        reports.report_crud, "owned_session", AsyncMock(return_value=None)
    )
    translated = AsyncMock()
    monkeypatch.setattr(service, "translated_report", translated)
    for read in (reports.read_student_report, reports.start_student_report):
        with pytest.raises(HTTPException) as error:
            await read(AsyncMock(), user_id=uuid4(), session_id=uuid4(), language="en")
        assert error.value.status_code == 404
    translated.assert_not_awaited()


async def test_model_failure_preserves_report_and_does_not_cache(setup):
    original = deepcopy(setup.body)
    setup.model.side_effect = service.ModelCallError(429)
    with pytest.raises(HTTPException) as error:
        await service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "en"
        )
    assert error.value.status_code == 503
    assert setup.body == original
    assert not setup.cache
    assert all(not lock.held for lock in setup.locks.values())


async def test_timeout_releases_lock_without_saving(setup, monkeypatch):
    monkeypatch.setattr(service, "REQUEST_SECONDS", 0.01)

    async def complete(**kwargs):
        await asyncio.Event().wait()

    setup.model.side_effect = complete
    with pytest.raises(HTTPException) as error:
        await service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "en"
        )
    assert error.value.status_code == 503
    assert not setup.cache
    assert all(not lock.held for lock in setup.locks.values())


async def test_oversize_legacy_report_is_rejected_before_billing(setup):
    setup.body["viewpoint_summary"] = "x" * 20001
    with pytest.raises(HTTPException) as error:
        await service.translated_report(
            setup.db, setup.attempt, setup.topic, setup.body, "en"
        )
    assert error.value.status_code == 413
    setup.model.assert_not_awaited()
