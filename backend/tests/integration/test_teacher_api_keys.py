"""Integration: key order, two tabs at once, and the single-key migration."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import UserRole
from app.core.migration import run_migrations
from app.crud import teacher_api_keys as keys_crud
from app.crud import user as user_crud
from app.schemas.teacher_ai_settings import ApiKeyOrderRequest, ApiKeyRequest
from app.services import teacher_ai_settings as service


def _key(name: str) -> ApiKeyRequest:
    return ApiKeyRequest(api_key=f"sk-or-v1-0000000000-{name}")


async def _teacher() -> uuid.UUID:
    async with AsyncSessionLocal() as db:
        user = await user_crud.create_user(
            db,
            account_id=f"keys-{uuid.uuid4().hex[:10]}",
            name="Teacher",
            password="password1",
            role=UserRole.TEACHER,
        )
        user_id = user.id
        await db.commit()
        return user_id


@pytest.mark.integration
def test_concurrent_adds_keep_the_limit_and_order_is_used() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        teacher_id = await _teacher()

        async def add(name: str):
            async with AsyncSessionLocal() as db:
                user = await user_crud.get_user_by_id(db, teacher_id)
                return await service.add_api_key(db, user, _key(name))

        results = await asyncio.gather(
            *(add(name) for name in "abcdefghijklm"), return_exceptions=True
        )
        refused = [r for r in results if isinstance(r, HTTPException)]
        assert [r.detail for r in refused] == ["API key limit reached"] * 3
        assert len(results) - len(refused) == 10

        async with AsyncSessionLocal() as db:
            rows = await keys_crud.list_keys(db, teacher_id)
            assert [row.position for row in rows] == list(range(10))
            wanted = [row.id for row in reversed(rows)]
            last = service.decrypt_api_key(rows[-1].ciphertext)
            user = await user_crud.get_user_by_id(db, teacher_id)
            await service.order_api_keys(db, user, ApiKeyOrderRequest(key_ids=wanted))
        async with AsyncSessionLocal() as db:
            assert [r.id for r in await keys_crud.list_keys(db, teacher_id)] == wanted
            key = await service.openrouter_api_key(db, teacher_id)
            assert key == last and len(key.backups) == 9
            user = await user_crud.get_user_by_id(db, teacher_id)
            await service.delete_api_key(db, user, wanted[0])
            assert len(await keys_crud.list_keys(db, teacher_id)) == 9
            await db.execute(
                text("DELETE FROM users WHERE id = :id"), {"id": teacher_id}
            )
            assert await keys_crud.list_keys(db, teacher_id) == []
            await db.commit()
        await engine.dispose()

    asyncio.run(_run())
