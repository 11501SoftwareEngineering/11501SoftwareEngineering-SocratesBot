"""Redis-backed login brute-force limits (per account).

Fail-open: Redis errors skip enforcement so login stays available when Redis is down.
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, status

from app.core.auth_policies import LOGIN_RATE_LIMITED_DETAIL
from app.core.config import settings
from app.core.rate_limit import RedisCounter, hit

logger = logging.getLogger(__name__)

_ACCOUNT_KEY = "login:fail:account:{account}"


def _account_key(account: str) -> str:
    return _ACCOUNT_KEY.format(account=account)


async def begin_login_attempt(
    redis: RedisCounter,
    *,
    account: str,
) -> None:
    """Reserve one attempt (INCR account); raise 429 when it exceeds max.

    Counts the in-flight attempt before password verify so concurrent callers
    cannot all observe an under-limit snapshot. Redis errors fail open.
    """
    retry_after = await hit(
        redis,
        _account_key(account),
        limit=settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
        window=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
        label="login",
    )
    if retry_after is None:
        return

    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=LOGIN_RATE_LIMITED_DETAIL,
        headers={"Retry-After": str(retry_after)},
    )


async def clear_login_failures(
    redis: RedisCounter,
    *,
    account: str,
) -> None:
    """After success: wipe account counter.

    Redis errors fail open (success path continues).
    """
    try:
        await redis.delete(_account_key(account))
    except Exception:
        logger.warning("login rate-limit clear failed; continuing", exc_info=True)
