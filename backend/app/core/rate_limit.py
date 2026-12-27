"""Shared fixed-window counter on Redis.

Fail-open: Redis errors skip enforcement so the API stays available when Redis is down.
"""

from __future__ import annotations

import logging
from typing import Protocol

logger = logging.getLogger(__name__)


class RedisCounter(Protocol):
    async def incr(self, name: str) -> int: ...

    async def expire(self, name: str, time: int) -> bool | int: ...

    async def delete(self, *names: str) -> int: ...

    async def ttl(self, name: str) -> int: ...


async def _bump(redis: RedisCounter, key: str, window: int) -> int:
    """INCR and ensure a TTL exists (repairs keys that lost expire)."""
    count = await redis.incr(key)
    ttl = await redis.ttl(key)
    if ttl < 0:
        await redis.expire(key, window)
    return count


async def hit(
    redis: RedisCounter, key: str, *, limit: int, window: int, label: str
) -> int | None:
    """Count one call. Return seconds to wait when over ``limit``, else None.

    The window starts at the first call; later calls do not extend it.
    """
    try:
        count = await _bump(redis, key, window)
    except Exception:
        logger.warning("%s rate-limit failed; allowing call", label, exc_info=True)
        return None

    if count <= limit:
        return None

    try:
        return max(1, await redis.ttl(key))
    except Exception:
        logger.warning("%s rate-limit ttl read failed", label, exc_info=True)
        return 1
