import asyncio
import functools
from types import SimpleNamespace
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import presence


class FakePipeline:
    def __init__(self, redis):
        self.redis = redis
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def zremrangebyscore(self, key, low, high):
        self.calls.append(("zremrangebyscore", key, high))

    def zcard(self, key):
        self.calls.append(("zcard", key))

    async def execute(self):
        if self.redis.fail:
            raise RedisConnectionError()
        results = []
        for call in self.calls:
            members = self.redis.members(call[1])
            if call[0] == "zremrangebyscore":
                stale = [m for m, score in members.items() if score <= call[2]]
                for member in stale:
                    del members[member]
                results.append(len(stale))
            else:
                results.append(len(members))
        return results


class FakeRedis:
    def __init__(self):
        self.sets: dict[str, dict[str, float]] = {}
        self.fail = False
        self.writes = 0

    def members(self, key):
        return self.sets.setdefault(key, {})

    async def zadd(self, key, mapping):
        if self.fail:
            raise RedisConnectionError()
        self.writes += 1
        self.members(key).update(mapping)

    async def zrem(self, key, member):
        if self.fail:
            raise RedisConnectionError()
        return int(self.members(key).pop(member, None) is not None)

    def pipeline(self, transaction=True):
        return FakePipeline(self)


@pytest.fixture
def redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(presence, "redis_client", fake)
    monkeypatch.setattr(presence, "_last_touch", {})
    return fake


def run(test):
    """Run an async test body with asyncio.run (no pytest-asyncio here)."""

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        asyncio.run(test(*args, **kwargs))

    return wrapper


def person():
    return SimpleNamespace(id=uuid4())


async def settle():
    await asyncio.gather(*presence._pending)


def online(redis):
    return set(redis.members(presence.PRESENCE_KEY))


@run
async def test_touch_records_every_user_in_one_set(redis):
    student, teacher = person(), person()
    presence.touch(student)
    presence.touch(teacher)
    await settle()

    assert online(redis) == {str(student.id), str(teacher.id)}


@run
async def test_touch_writes_at_most_once_per_interval(redis, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(presence.time, "monotonic", lambda: clock[0])
    user = person()

    presence.touch(user)
    clock[0] += presence.TOUCH_INTERVAL_SECONDS - 1
    presence.touch(user)
    await settle()
    assert redis.writes == 1

    clock[0] += 1
    presence.touch(user)
    await settle()
    assert redis.writes == 2


@run
async def test_a_failed_write_is_retried_on_the_next_request(redis):
    user = person()
    redis.fail = True
    presence.touch(user)
    await settle()
    assert user.id not in presence._last_touch

    redis.fail = False
    presence.touch(user)
    await settle()
    assert online(redis) == {str(user.id)}


@run
async def test_refresh_count_drops_users_outside_the_window(redis):
    now = 10_000.0
    redis.sets[presence.PRESENCE_KEY] = {
        "recent": now - 10,
        "edge": now - presence.WINDOW_SECONDS + 1,
        "gone": now - presence.WINDOW_SECONDS - 1,
    }

    await presence.refresh_count(now)

    assert online(redis) == {"recent", "edge"}
    assert presence.online_users._value.get() == 2


@run
async def test_forget_removes_the_user_at_once(redis):
    user = person()
    presence.touch(user)
    await settle()

    presence.forget(user.id)
    await settle()

    assert online(redis) == set()
    assert user.id not in presence._last_touch


@run
async def test_touch_and_forget_swallow_redis_errors(redis):
    redis.fail = True
    presence.touch(person())
    presence.forget(uuid4())
    await settle()
    assert presence._last_touch == {}


@run
async def test_watch_presence_keeps_running_after_a_failed_refresh(redis, monkeypatch):
    calls = []

    async def flaky(now=None):
        calls.append(now)
        if len(calls) == 1:
            raise RedisConnectionError()
        if len(calls) == 3:
            raise asyncio.CancelledError()

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(presence, "refresh_count", flaky)
    monkeypatch.setattr(presence.asyncio, "sleep", no_sleep)

    with pytest.raises(asyncio.CancelledError):
        await presence.watch_presence()
    assert len(calls) == 3
