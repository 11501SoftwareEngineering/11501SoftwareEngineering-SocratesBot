"""Who is online: users seen on an authenticated request in the last few minutes.

Each authenticated request records ``user_id -> last seen`` in the Redis sorted
set ``presence:online``. A background loop drops users not seen within
``WINDOW_SECONDS`` and publishes the remaining count as the Prometheus gauge
``online_users``.

Only the user id and a timestamp are stored, and only until the user goes
quiet. A user with several tabs or devices counts once. A page left idle
longer than the window counts as offline (there is no client heartbeat).

Writes are throttled per process and run in the background, so presence never
slows down or fails a request.
"""

import asyncio
import logging
import time
from uuid import UUID

from prometheus_client import Gauge

from app.core.redis import redis_client
from app.models.user import User

logger = logging.getLogger("app.presence")

WINDOW_SECONDS = 300
TOUCH_INTERVAL_SECONDS = 30
REFRESH_SECONDS = 15

PRESENCE_KEY = "presence:online"

online_users = Gauge(
    "online_users",
    f"Users seen on an authenticated request in the last {WINDOW_SECONDS} s",
)

# user_id -> monotonic time of the last write from this process
_last_touch: dict[UUID, float] = {}
_pending: set[asyncio.Task] = set()


def _spawn(coro) -> None:
    # Only called from request handlers, so a running loop always exists.
    task = asyncio.get_running_loop().create_task(coro)
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def _record(user_id: UUID, seen_at: float) -> None:
    try:
        await redis_client.zadd(PRESENCE_KEY, {str(user_id): seen_at})
    except Exception:
        # Let the next request retry instead of waiting out the throttle.
        _last_touch.pop(user_id, None)
        logger.info("presence write failed")


def touch(user: User) -> None:
    """Mark the user as online. Throttled, non-blocking and never raises."""
    now = time.monotonic()
    last = _last_touch.get(user.id)
    if last is not None and now - last < TOUCH_INTERVAL_SECONDS:
        return
    _last_touch[user.id] = now
    _spawn(_record(user.id, time.time()))


async def _remove(user_id: UUID) -> None:
    try:
        await redis_client.zrem(PRESENCE_KEY, str(user_id))
    except Exception:
        logger.info("presence removal failed")


def forget(user_id: UUID) -> None:
    """Mark the user as offline at once (logout revokes every session)."""
    _last_touch.pop(user_id, None)
    _spawn(_remove(user_id))


async def refresh_count(now: float | None = None) -> None:
    """Drop users not seen within the window and publish the count."""
    cutoff = (time.time() if now is None else now) - WINDOW_SECONDS
    async with redis_client.pipeline(transaction=False) as pipe:
        pipe.zremrangebyscore(PRESENCE_KEY, "-inf", cutoff)
        pipe.zcard(PRESENCE_KEY)
        _removed, count = await pipe.execute()
    online_users.set(count)
    # Keep the throttle table bounded to users seen within the window.
    stale = time.monotonic() - WINDOW_SECONDS
    for user_id in [u for u, t in _last_touch.items() if t < stale]:
        _last_touch.pop(user_id, None)


async def watch_presence() -> None:
    """Refresh ``online_users`` every ``REFRESH_SECONDS`` until cancelled."""
    while True:
        try:
            await refresh_count()
        except Exception:
            logger.info("presence refresh failed")
        await asyncio.sleep(REFRESH_SECONDS)
