"""Process-local key pools: the system's and each teacher's. Never log their values."""

import math
import threading
import time
from collections import OrderedDict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache
from uuid import UUID

from app.core.config import settings


def parse_keys(raw: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(key.strip() for key in raw.split(",") if key.strip()))


def cooldown_seconds(status: int, retry_after: str | None) -> float:
    # Only rate limiting (429) clears by itself soon.
    default = 60.0 if status == 429 else 300.0
    if retry_after is None:
        return default
    try:
        seconds = float(retry_after)
    except ValueError:
        try:
            deadline = parsedate_to_datetime(retry_after)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=UTC)
            seconds = (deadline - datetime.now(UTC)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return default
    return seconds if math.isfinite(seconds) and seconds >= 0 else default


class KeyPool:
    """Keys with cooldowns: round robin, or the first healthy one when ``ordered``."""

    def __init__(
        self, keys: tuple[str, ...], clock=time.monotonic, *, ordered: bool = False
    ):
        self._keys = keys
        self._ordered = ordered
        self._clock = clock
        self._cursor = 0
        self._until = [0.0] * len(keys)
        self._lock = threading.Lock()

    def __repr__(self):
        return f"KeyPool(size={len(self)})"

    def __len__(self):
        return len(self._keys)

    def pick(self, exclude: set[int]) -> tuple[int, str] | None:
        with self._lock:
            now = self._clock()
            for step in range(len(self)):
                index = (self._cursor + step) % len(self)
                if index not in exclude and self._until[index] <= now:
                    if not self._ordered:
                        self._cursor = (index + 1) % len(self)
                    return index, self._keys[index]
        return None

    def soonest(self, exclude: set[int]) -> tuple[int, str] | None:
        """The key whose cooldown ends first, for when no other key is healthy."""
        with self._lock:
            left = [index for index in range(len(self)) if index not in exclude]
            if not left:
                return None
            index = min(left, key=self._until.__getitem__)
            return index, self._keys[index]

    def holds(self, keys: tuple[str, ...]) -> bool:
        return self._keys == keys

    def cool(self, index: int, seconds: float):
        with self._lock:
            self._until[index] = max(self._until[index], self._clock() + seconds)


@lru_cache(maxsize=1)
def _pool_for(keys: tuple[str, ...]) -> KeyPool:
    return KeyPool(keys)


def server_key_pool() -> KeyPool | None:
    keys = parse_keys(settings.OPENROUTER_API_KEYS.get_secret_value())
    return _pool_for(keys) if keys else None


_MAX_TEACHER_POOLS = 256
_teacher_pools: OrderedDict[UUID, KeyPool] = OrderedDict()
_teacher_pools_lock = threading.Lock()


def teacher_key_pool(teacher_id: UUID, keys: tuple[str, ...]) -> KeyPool:
    """The teacher's pool; a new one, without cooldowns, once the keys change."""
    with _teacher_pools_lock:
        pool = _teacher_pools.get(teacher_id)
        if pool is None or not pool.holds(keys):
            pool = _teacher_pools[teacher_id] = KeyPool(keys, ordered=True)
        _teacher_pools.move_to_end(teacher_id)
        if len(_teacher_pools) > _MAX_TEACHER_POOLS:
            _teacher_pools.popitem(last=False)
        return pool


def forget_teacher_pool(teacher_id: UUID) -> None:
    """Drop the pool after a key change, so a removed key does not stay in memory."""
    with _teacher_pools_lock:
        _teacher_pools.pop(teacher_id, None)
