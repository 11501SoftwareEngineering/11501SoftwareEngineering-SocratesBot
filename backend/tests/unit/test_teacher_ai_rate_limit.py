"""Per-user limit on teacher-side AI endpoints (#397)."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from app.api.deps import limit_teacher_ai
from app.api.v1.routes import inquiry, student_sessions, summaries, topics, users
from app.core.config import settings
from app.core.teacher_ai_rate_limit import (
    TEACHER_AI_RATE_LIMITED_DETAIL,
    enforce_teacher_ai_limit,
)


class _ClockRedis:
    """In-memory counters with a clock the test can move forward."""

    def __init__(self) -> None:
        self.now = 0
        self.values: dict[str, int] = {}
        self.expires: dict[str, int] = {}

    def _purge(self, name: str) -> None:
        if name in self.expires and self.expires[name] <= self.now:
            del self.expires[name]
            self.values.pop(name, None)

    async def incr(self, name: str) -> int:
        self._purge(name)
        self.values[name] = self.values.get(name, 0) + 1
        return self.values[name]

    async def expire(self, name: str, time: int) -> bool:
        self.expires[name] = self.now + time
        return True

    async def delete(self, *names: str) -> int:
        return sum(self.values.pop(name, None) is not None for name in names)

    async def ttl(self, name: str) -> int:
        self._purge(name)
        if name not in self.values:
            return -2
        return self.expires[name] - self.now if name in self.expires else -1


class _BrokenRedis(_ClockRedis):
    async def incr(self, name: str) -> int:
        raise ConnectionError("redis down")


@pytest.fixture(autouse=True)
def _limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "TEACHER_AI_RATE_LIMIT_PER_MINUTE", 10)
    monkeypatch.setattr(settings, "TEACHER_AI_RATE_LIMIT_PER_DAY", 200)


def test_eleventh_call_is_refused_then_recovers_after_a_minute() -> None:
    redis, user = _ClockRedis(), uuid4()

    async def run() -> None:
        for _ in range(10):
            await enforce_teacher_ai_limit(redis, user_id=user)
        redis.now = 20
        with pytest.raises(HTTPException) as exc:
            await enforce_teacher_ai_limit(redis, user_id=user)
        assert exc.value.status_code == 429
        assert exc.value.detail == TEACHER_AI_RATE_LIMITED_DETAIL
        assert exc.value.headers == {"Retry-After": "40"}
        redis.now = 60
        await enforce_teacher_ai_limit(redis, user_id=user)

    asyncio.run(run())


def test_users_are_counted_separately() -> None:
    redis, first, second = _ClockRedis(), uuid4(), uuid4()

    async def run() -> None:
        for _ in range(10):
            await enforce_teacher_ai_limit(redis, user_id=first)
        with pytest.raises(HTTPException):
            await enforce_teacher_ai_limit(redis, user_id=first)
        await enforce_teacher_ai_limit(redis, user_id=second)

    asyncio.run(run())


def test_daily_limit_ignores_calls_refused_by_the_minute_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "TEACHER_AI_RATE_LIMIT_PER_MINUTE", 2)
    monkeypatch.setattr(settings, "TEACHER_AI_RATE_LIMIT_PER_DAY", 3)
    redis, user = _ClockRedis(), uuid4()

    async def run() -> None:
        for _ in range(2):
            await enforce_teacher_ai_limit(redis, user_id=user)
        for _ in range(5):
            with pytest.raises(HTTPException):
                await enforce_teacher_ai_limit(redis, user_id=user)
        redis.now = 60
        await enforce_teacher_ai_limit(redis, user_id=user)
        with pytest.raises(HTTPException) as exc:
            await enforce_teacher_ai_limit(redis, user_id=user)
        assert exc.value.headers == {"Retry-After": str(86_400 - 60)}

    asyncio.run(run())


def test_redis_failure_allows_the_call() -> None:
    asyncio.run(enforce_teacher_ai_limit(_BrokenRedis(), user_id=uuid4()))


def test_only_the_teacher_ai_routes_are_limited() -> None:
    limited = {
        route.path
        for module in (inquiry, summaries, student_sessions, topics, users)
        for route in module.router.routes
        if isinstance(route, APIRoute)
        and any(d.call is limit_teacher_ai for d in route.dependant.dependencies)
    }
    assert limited == {
        "/courses/{courseId}/topics",
        "/topics/{topicId}/setup/generate",
        "/topics/{topicId}/setup/refine",
        "/topics/{topicId}/setup/opening-message",
        "/topics/{topicId}/summary/discuss",
        "/users/me/ai/model/test",
    }
