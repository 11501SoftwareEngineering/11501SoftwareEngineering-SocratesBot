"""Per-user limit shared by the teacher-side endpoints that call the model."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.rate_limit import RedisCounter, hit

TEACHER_AI_RATE_LIMITED_DETAIL = "Too many AI requests. Try again later."

_MINUTE_SECONDS = 60
_DAY_SECONDS = 86_400


async def enforce_teacher_ai_limit(redis: RedisCounter, *, user_id: UUID) -> None:
    """Count one AI call for this user; raise 429 when over either limit.

    The minute limit is checked first, so calls it refuses do not use up the
    daily allowance.
    """
    windows = (
        ("minute", settings.TEACHER_AI_RATE_LIMIT_PER_MINUTE, _MINUTE_SECONDS),
        ("day", settings.TEACHER_AI_RATE_LIMIT_PER_DAY, _DAY_SECONDS),
    )
    for name, limit, window in windows:
        retry_after = await hit(
            redis,
            f"teacher_ai:{name}:{user_id}",
            limit=limit,
            window=window,
            label="teacher AI",
        )
        if retry_after is not None:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=TEACHER_AI_RATE_LIMITED_DETAIL,
                headers={"Retry-After": str(retry_after)},
            )
