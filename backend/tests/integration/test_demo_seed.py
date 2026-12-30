"""Integration: the demo pack can run again and be reset without side effects."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal, engine
from app.core.migration import run_migrations
from app.crud.teacher_api_keys import add_key, list_keys
from app.crud.user import get_user_by_account
from app.models.course import Course
from app.models.session import Session
from scripts.seed import demo_catalog as c
from scripts.seed.packs.demo import COURSE_IDS, clear_demo, seed_demo


@pytest.mark.integration
def test_demo_seed_is_repeatable_and_resettable() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        # Never committed, so a developer's own demo data stays as it was.
        async with AsyncSessionLocal() as db:

            async def counts() -> tuple[int, int]:
                courses = await db.scalar(select(func.count()).select_from(Course))
                sessions = await db.scalar(select(func.count()).select_from(Session))
                return courses or 0, sessions or 0

            await clear_demo(db)
            before = await counts()
            await seed_demo(db)
            seeded = await counts()
            await seed_demo(db)
            assert await counts() == seeded
            assert seeded[0] == before[0] + len(COURSE_IDS)

            student = await get_user_by_account(db, c.STUDENT_1.account_id)
            assert student is not None
            student.name = "改過的名字"
            teacher = await get_user_by_account(db, c.TEACHER.account_id)
            assert teacher is not None
            own_key = await add_key(
                db, teacher.id, ciphertext="x", masked_key="sk-...mine", position=9
            )
            await clear_demo(db)
            assert [row.id for row in await list_keys(db, teacher.id)] == [own_key.id]
            assert await counts() == before
            assert student.name == c.STUDENT_1.name
            await seed_demo(db)
            assert await counts() == seeded
            await db.rollback()

    asyncio.run(_run())
