"""FastAPI ``Depends`` entrypoints for auth and shared resources."""

from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authz import enforce_must_change_password, is_super_admin
from app.core.cookies import (
    REFRESH_COOKIE,
    set_access_header,
    set_refresh_cookies,
)
from app.core.database import get_db
from app.core.enums import UserRole
from app.core.exceptions import AuthRequired
from app.core.http_methods import SAFE_RENEW_METHODS
from app.core.presence import touch as touch_presence
from app.core.redis import get_redis
from app.core.security import create_access_token, decode_access_token
from app.core.teacher_ai_rate_limit import enforce_teacher_ai_limit
from app.crud import auth, user
from app.crud.auth import RenewOutcome
from app.models.user import User

__all__ = [
    "ActiveUser",
    "CurrentUser",
    "SuperAdminUser",
    "TeacherUser",
    "UserAccount",
    "get_current_active_user",
    "get_current_user",
    "get_db",
    "get_redis",
    "limit_teacher_ai",
    "require_non_admin",
    "require_super_admin",
    "require_teacher",
    "require_user_account",
]


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization")
    if header is None:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return None
    return value.strip() or None


def _claims_from_access(access: str) -> tuple[UUID, UUID | None] | None:
    """Return ``(user id, session id)`` of a validly signed access token.

    An expired token has no session id: it grants no access, but still tells
    whose refresh cookie may renew it. Tokens without ``sid`` are invalid.
    """
    try:
        try:
            payload = decode_access_token(access)
        except jwt.ExpiredSignatureError:
            payload = decode_access_token(access, allow_expired=True)
            return UUID(str(payload["sub"])), None
        return UUID(str(payload["sub"])), UUID(str(payload["sid"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


async def get_current_user(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Resolve the user from Bearer access; silent-renew on GET/HEAD only.

    Writes never renew from the refresh cookie (expired Bearer → 401).
    An expired or revoked Bearer may renew only from the same user's cookie, and
    never clears cookies: they may belong to a newer session in this browser.

    Raises:
        AuthRequired: if Bearer is missing/invalid and renew is not allowed.
    """
    access = _bearer_token(request)
    claims = _claims_from_access(access) if access else None
    bearer_user_id, session_id = claims or (None, None)
    if (
        bearer_user_id is not None
        and session_id is not None
        and await auth.session_exists(db, session_id, bearer_user_id)
    ):
        current_user = await user.get_user_by_id(db, bearer_user_id)
        if current_user is not None:
            touch_presence(current_user)
            return current_user

    if request.method not in SAFE_RENEW_METHODS:
        raise AuthRequired()

    refresh_cookie = request.cookies.get(REFRESH_COOKIE)
    if not refresh_cookie:
        raise AuthRequired()

    # renew_with_lock takes its own connection; give this one back first.
    await db.rollback()
    renew_cookie = await auth.renew_with_lock(
        refresh_cookie, expected_user_id=bearer_user_id
    )
    if renew_cookie.user_id is None or renew_cookie.session_id is None:
        raise AuthRequired(clear_cookies=bearer_user_id is None)

    current_user = await user.get_user_by_id(db, renew_cookie.user_id)
    if current_user is None:
        raise AuthRequired(clear_cookies=True)

    access_jwt = create_access_token(
        subject=current_user.id,
        role=UserRole(current_user.role),
        session_id=renew_cookie.session_id,
    )
    set_access_header(response, access_jwt)
    if (
        renew_cookie.outcome is RenewOutcome.ROTATED
        and renew_cookie.raw_refresh
        and renew_cookie.raw_csrf
    ):
        set_refresh_cookies(
            response,
            refresh_token=renew_cookie.raw_refresh,
            csrf_token=renew_cookie.raw_csrf,
        )

    touch_presence(current_user)
    return current_user


async def get_current_active_user(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Authenticated user under the password-change gate."""
    enforce_must_change_password(current_user, path=request.url.path)
    return current_user


async def require_super_admin(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    """Require config elevation (``SUPER_ADMIN_ACCOUNTS``), not API ``role``."""
    if not is_super_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user


async def require_non_admin(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    """Refuse config-elevated admins, whatever their DB role.

    Guards every student / teacher router (see ``app.api.v1.router``).
    """
    if is_super_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts cannot use student or teacher features",
        )
    return current_user


async def require_teacher(
    current_user: Annotated[User, Depends(require_non_admin)],
) -> User:
    """Require global ``UserRole.TEACHER`` (e.g. to create a course)."""
    if current_user.role != UserRole.TEACHER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teacher privileges required",
        )
    return current_user


async def require_user_account(
    current_user: Annotated[User, Depends(require_non_admin)],
) -> User:
    """Require global ``UserRole.USER`` (e.g. to join a course by invite code)."""
    if current_user.role != UserRole.USER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Student privileges required",
        )
    return current_user


async def limit_teacher_ai(
    current_user: Annotated[User, Depends(get_current_active_user)],
    redis: Annotated[Redis, Depends(get_redis)],
) -> None:
    """Count one teacher-side AI call for this user; 429 when over the limit."""
    await enforce_teacher_ai_limit(redis, user_id=current_user.id)


CurrentUser = Annotated[User, Depends(get_current_user)]
ActiveUser = Annotated[User, Depends(get_current_active_user)]
SuperAdminUser = Annotated[User, Depends(require_super_admin)]
TeacherUser = Annotated[User, Depends(require_teacher)]
UserAccount = Annotated[User, Depends(require_user_account)]
