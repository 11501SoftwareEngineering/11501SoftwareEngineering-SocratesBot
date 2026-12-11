"""Integration: deleting a teacher or student cascades their account rows."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import UserRole
from app.core.migration import run_migrations
from app.crud import auth as auth_crud
from app.crud import user as user_crud
from app.models.user import RefreshToken, UserLanguage, UserPassword


@pytest.mark.integration
def test_delete_teacher_cascades_password_language_and_refresh() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        account = f"teacher-cascade-{uuid.uuid4().hex[:10]}"

        async with AsyncSessionLocal() as db:
            teacher = await user_crud.create_user(
                db,
                account_id=account,
                name="Cascade Teacher",
                password="password1",
                role=UserRole.TEACHER,
                must_change_password=True,
            )
            teacher_id = teacher.id
            await auth_crud.create_refresh_token(db, teacher_id)

            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(UserPassword)
                    .where(UserPassword.user_id == teacher_id)
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(UserLanguage)
                    .where(UserLanguage.user_id == teacher_id)
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(RefreshToken)
                    .where(RefreshToken.user_id == teacher_id)
                )
                == 1
            )

            await user_crud.delete_user(db, teacher)

            assert await user_crud.get_user_by_id(db, teacher_id) is None
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(UserPassword)
                    .where(UserPassword.user_id == teacher_id)
                )
                == 0
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(UserLanguage)
                    .where(UserLanguage.user_id == teacher_id)
                )
                == 0
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(RefreshToken)
                    .where(RefreshToken.user_id == teacher_id)
                )
                == 0
            )

    asyncio.run(_run())


@pytest.mark.integration
def test_delete_student_cascades_password_language_and_refresh() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        account = f"student-cascade-{uuid.uuid4().hex[:10]}"

        async with AsyncSessionLocal() as db:
            student = await user_crud.create_user(
                db,
                account_id=account,
                name="Cascade Student",
                password="password1",
                role=UserRole.USER,
            )
            student_id = student.id
            await auth_crud.create_refresh_token(db, student_id)

            await user_crud.delete_user(db, student)

            assert await user_crud.get_user_by_id(db, student_id) is None
            for model in (UserPassword, UserLanguage, RefreshToken):
                assert (
                    await db.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.user_id == student_id)
                    )
                    == 0
                )

    asyncio.run(_run())
