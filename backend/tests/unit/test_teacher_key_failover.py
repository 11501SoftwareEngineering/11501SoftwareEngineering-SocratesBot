"""A teacher's backup keys take over when the first is refused."""

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.services import ai_usage, key_pool
from app.services.ai_usage import AttributedKey
from app.services.key_pool import (
    KeyPool,
    cooldown_seconds,
    forget_teacher_pool,
    teacher_key_pool,
)
from app.services.model_client import ModelCallError, OpenAIChatClient

pytestmark = pytest.mark.anyio
LIMIT = {"error": {"metadata": {"limit_source": "openrouter_key_limit"}}}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def begin(monkeypatch):
    monkeypatch.setattr(settings, "OPENROUTER_API_KEYS", SecretStr("system-key"))
    key_pool._teacher_pools.clear()
    begin = AsyncMock(return_value=None)
    monkeypatch.setattr(ai_usage, "begin", begin)
    return begin


def teacher_key(*keys: str, teacher: UUID | None = None) -> AttributedKey:
    first, *backups = keys
    return AttributedKey(first, teacher or uuid4(), "teacher", backups=tuple(backups))


async def call(key, replies: dict[str, httpx.Response]) -> list[str]:
    """Make one model call; return the keys sent. Unlisted keys answer."""
    seen = []

    def handler(request):
        sent = request.headers["Authorization"].removeprefix("Bearer ")
        seen.append(sent)
        return replies.get(
            sent,
            httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]}),
        )

    try:
        await OpenAIChatClient(transport=httpx.MockTransport(handler)).complete_object(
            name="dialogue_status",
            schema={},
            instructions="Return JSON",
            material="test",
            api_key=key,
        )
    except ModelCallError as exc:
        seen.append(f"error {exc.status_code}")
    return seen


async def test_the_first_key_is_always_preferred():
    key = teacher_key("one", "two")
    for _ in range(3):
        assert await call(key, {}) == ["one"]


@pytest.mark.parametrize(
    "refusal",
    [
        httpx.Response(401),
        httpx.Response(402),
        httpx.Response(429),
        httpx.Response(403, json=LIMIT),
    ],
    ids=["revoked", "no-credit", "rate-limited", "key-limit"],
)
async def test_a_refused_key_hands_over_and_rests(refusal, begin):
    key = teacher_key("one", "two")
    assert await call(key, {"one": refusal}) == ["one", "two"]
    # Each attempt is metered against the teacher.
    assert [c.args[0] is key for c in begin.call_args_list] == [True, True]
    assert await call(key, {}) == ["two"]


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(400),
        httpx.Response(403),
        httpx.Response(403, json={"error": {"metadata": {"reasons": ["violence"]}}}),
        httpx.Response(500),
        httpx.Response(503),
    ],
    ids=["bad-request", "bare-403", "moderation", "500", "503"],
)
async def test_failures_that_are_not_about_the_key_stay_on_it(reply):
    key = teacher_key("one", "two")
    assert await call(key, {"one": reply}) == ["one", f"error {reply.status_code}"]


async def test_never_reaches_the_system_key_and_stops_after_three():
    key = teacher_key("one", "two", "three", "four")
    replies = {name: httpx.Response(402) for name in ("one", "two", "three", "four")}
    assert await call(key, replies) == ["one", "two", "three", "error 402"]


async def test_all_keys_resting_still_tries_the_one_that_recovers_first():
    key = teacher_key("one", "two")
    out = httpx.Response(402)
    limited = httpx.Response(429, headers={"Retry-After": "5"})
    assert await call(key, {"one": out, "two": limited}) == ["one", "two", "error 429"]
    assert await call(key, {}) == ["two"]


async def test_a_refusal_still_falls_back_to_the_resting_key_that_recovers_first():
    teacher = uuid4()
    pool = teacher_key_pool(teacher, ("one", "two", "three"))
    pool.cool(1, 300)
    pool.cool(2, 60)
    key = teacher_key("one", "two", "three", teacher=teacher)
    assert await call(key, {"one": httpx.Response(402)}) == ["one", "three"]


async def test_a_single_key_is_not_rested():
    key = teacher_key("only")
    assert await call(key, {"only": httpx.Response(402)}) == ["only", "error 402"]
    assert await call(key, {}) == ["only"]


async def test_changed_keys_get_a_new_pool_and_teachers_are_separate():
    teacher = uuid4()
    pool = teacher_key_pool(teacher, ("one", "two"))
    pool.cool(0, 1000)
    assert teacher_key_pool(teacher, ("one", "two")) is pool
    assert teacher_key_pool(uuid4(), ("one", "two")).pick(set()) == (0, "one")
    assert teacher_key_pool(teacher, ("two", "one")).pick(set()) == (0, "two")
    forget_teacher_pool(teacher)
    assert teacher not in key_pool._teacher_pools


async def test_pool_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(key_pool, "_MAX_TEACHER_POOLS", 2)
    for _ in range(5):
        teacher_key_pool(uuid4(), ("one", "two"))
    assert len(key_pool._teacher_pools) == 2


async def test_ordered_pool_returns_to_the_first_key_after_its_rest():
    now = [0]
    pool = KeyPool(("one", "two"), lambda: now[0], ordered=True)
    pool.cool(0, cooldown_seconds(401, None))
    assert pool.pick(set()) == (1, "two")
    now[0] = 300
    assert pool.pick(set()) == (0, "one")
