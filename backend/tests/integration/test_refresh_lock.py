"""Concurrency tests for refresh rotation ``SELECT … FOR UPDATE``."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import Response
from sqlalchemy import func, select, update

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.cookies import REFRESH_COOKIE
from app.core.database import AsyncSessionLocal, engine
from app.core.enums import UserRole
from app.core.exceptions import AuthRequired
from app.core.migration import run_migrations
from app.core.security import create_access_token, hash_password, hash_token
from app.crud.auth import (
    RenewOutcome,
    create_refresh_token,
    get_active_user_id_for_refresh,
    renew_with_lock,
    revoke_all_for_user,
    session_exists,
)
from app.models.user import RefreshToken, User, UserPassword


async def _prepare_db() -> None:
    # Each asyncio.run() gets a new loop; drop pooled asyncpg connections first.
    await engine.dispose()
    await run_migrations()


async def _seed_user_with_refresh() -> tuple[uuid.UUID, str]:
    user_id = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        user = User(
            id=user_id,
            account_id=f"lock-{user_id.hex[:8]}",
            name="Lock Test",
            role=UserRole.USER.value,
        )
        user.password = UserPassword(
            password_hash=hash_password("password1"),
            must_change_password=False,
        )
        db.add(user)
        await db.commit()
        _, raw = await create_refresh_token(db, user_id)
    return user_id, raw


async def _assert_active_count(user_id: uuid.UUID, expected: int) -> None:
    async with AsyncSessionLocal() as db:
        active = await db.scalar(
            select(func.count())
            .select_from(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
        )
    assert active == expected


async def _session_works(user_id: uuid.UUID, session_id: uuid.UUID | None) -> bool:
    assert session_id is not None
    async with AsyncSessionLocal() as db:
        return await session_exists(db, session_id, user_id)


@pytest.mark.integration
def test_refresh_lock_concurrent_and_post_grace_theft() -> None:
    """One event loop: concurrent ACCESS_ONLY, then post-grace revoke-all."""

    async def _run() -> None:
        await _prepare_db()
        user_id, raw = await _seed_user_with_refresh()

        results = await asyncio.gather(
            renew_with_lock(raw),
            renew_with_lock(raw),
        )
        outcomes = {r.outcome for r in results}
        assert RenewOutcome.ROTATED in outcomes
        assert RenewOutcome.REJECTED not in outcomes
        assert outcomes <= {RenewOutcome.ROTATED, RenewOutcome.ACCESS_ONLY}
        await _assert_active_count(user_id, 1)
        # A plain renew must not sign out the user's other tabs.
        for result in results:
            assert await _session_works(user_id, result.session_id)

        user_id2, raw2 = await _seed_user_with_refresh()
        first = await renew_with_lock(raw2)
        assert first.outcome is RenewOutcome.ROTATED

        past = datetime.now(UTC) - timedelta(
            seconds=settings.REFRESH_REUSE_GRACE_SECONDS + 1
        )
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.token_hash == hash_token(raw2))
                .values(revoked_at=past)
            )
            await db.commit()

        second = await renew_with_lock(raw2)
        assert second.outcome is RenewOutcome.REJECTED
        await _assert_active_count(user_id2, 0)
        assert not await _session_works(user_id2, first.session_id)

        # Replaying the stolen cookie must not end the victim's next session.
        async with AsyncSessionLocal() as db:
            _, relogin = await create_refresh_token(db, user_id2)
        assert (await renew_with_lock(raw2)).outcome is RenewOutcome.REJECTED
        assert (await renew_with_lock(relogin)).outcome is RenewOutcome.ROTATED

    asyncio.run(_run())


@pytest.mark.integration
def test_refresh_unknown_expired_and_revoke_helpers() -> None:
    """Cover unknown/expired renew paths plus revoke/lookup helpers."""

    async def _run() -> None:
        await _prepare_db()

        unknown = await renew_with_lock("never-issued-refresh")
        assert unknown.outcome is RenewOutcome.REJECTED

        user_id, raw = await _seed_user_with_refresh()
        async with AsyncSessionLocal() as db:
            assert await get_active_user_id_for_refresh(db, raw) == user_id
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.token_hash == hash_token(raw))
                .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
            await db.commit()
            assert await get_active_user_id_for_refresh(db, raw) is None

        expired = await renew_with_lock(raw)
        assert expired.outcome is RenewOutcome.REJECTED

        user_id2, raw2 = await _seed_user_with_refresh()
        async with AsyncSessionLocal() as db:
            await revoke_all_for_user(db, user_id2)
            await db.commit()
            assert await get_active_user_id_for_refresh(db, raw2) is None

        after_logout = await renew_with_lock(raw2)
        assert after_logout.outcome is RenewOutcome.REJECTED
        await _assert_active_count(user_id2, 0)

        # A device still holding the old cookie must not end the next session.
        async with AsyncSessionLocal() as db:
            _, new_raw = await create_refresh_token(db, user_id2)
        assert (await renew_with_lock(raw2)).outcome is RenewOutcome.REJECTED
        assert (await renew_with_lock(new_raw)).outcome is RenewOutcome.ROTATED

    asyncio.run(_run())


@pytest.mark.integration
def test_renew_rejects_another_users_cookie() -> None:
    async def _run() -> None:
        await _prepare_db()
        user_id, raw = await _seed_user_with_refresh()

        other = await renew_with_lock(raw, expected_user_id=uuid.uuid4())
        assert other.outcome is RenewOutcome.REJECTED
        # The cookie was not used up: its owner can still renew.
        own = await renew_with_lock(raw, expected_user_id=user_id)
        assert own.outcome is RenewOutcome.ROTATED

    asyncio.run(_run())


@pytest.mark.integration
def test_revoke_during_renew_leaves_no_session() -> None:
    async def _run() -> None:
        await _prepare_db()
        user_id, raw = await _seed_user_with_refresh()
        async with AsyncSessionLocal() as blocker, AsyncSessionLocal() as db:
            await blocker.scalar(
                select(RefreshToken.id)
                .where(RefreshToken.user_id == user_id)
                .with_for_update()
            )
            renew = asyncio.create_task(renew_with_lock(raw))
            await asyncio.sleep(0.2)
            revoke = asyncio.create_task(revoke_all_for_user(db, user_id))
            await asyncio.sleep(0.2)
            await blocker.rollback()
            await asyncio.gather(renew, revoke)
            await db.commit()
        await _assert_active_count(user_id, 0)

    asyncio.run(_run())


@pytest.mark.integration
def test_many_revoked_bearers_do_not_exhaust_the_pool() -> None:
    """Each request must release its connection before the renew takes another."""

    async def _run() -> None:
        await _prepare_db()
        user_id, raw = await _seed_user_with_refresh()
        revoked = create_access_token(
            subject=user_id, role=UserRole.USER, session_id=uuid.uuid4()
        )
        request = SimpleNamespace(
            method="GET",
            headers={"Authorization": f"Bearer {revoked}"},
            cookies={REFRESH_COOKIE: raw},
        )

        async def _get() -> uuid.UUID | None:
            async with AsyncSessionLocal() as db:
                try:
                    user = await get_current_user(request, Response(), db)  # type: ignore[arg-type]
                except AuthRequired:
                    return None
                return user.id

        async with asyncio.timeout(15):
            users = await asyncio.gather(*(_get() for _ in range(20)))
        assert set(users) == {user_id}

    asyncio.run(_run())
