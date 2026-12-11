"""Integration: a student who left or was removed rejoins with the invite code."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import UserRole
from app.core.migration import run_migrations
from app.crud import course as course_crud
from app.crud import session as session_crud
from app.crud import user as user_crud
from app.models.course import CourseMembership
from app.schemas.course import CourseJoinRequest
from app.services import courses as courses_service
from app.services.course_invites import generate_invite_code


@pytest.mark.integration
def test_left_or_removed_student_rejoins_with_invite() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        suffix = uuid.uuid4().hex[:10]

        async with AsyncSessionLocal() as db:
            teacher = await user_crud.create_user(
                db,
                account_id=f"soft-t-{suffix}",
                name="Soft Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            student = await user_crud.create_user(
                db,
                account_id=f"soft-s-{suffix}",
                name="Soft Student",
                password="password1",
                role=UserRole.USER,
            )
            invite = generate_invite_code()
            course = await course_crud.create_course_with_instructor(
                db,
                name="Soft Course",
                description=None,
                created_by=teacher.id,
                invitation_code=invite,
            )
            await course_crud.add_student_membership(
                db, course_id=course.id, user_id=student.id
            )
            await db.commit()

            student_row = await user_crud.get_user_by_id(db, student.id)
            assert student_row is not None

            async def membership() -> CourseMembership:
                row = await db.scalar(
                    select(CourseMembership)
                    .where(
                        CourseMembership.course_id == course.id,
                        CourseMembership.user_id == student.id,
                    )
                    .execution_options(populate_existing=True)
                )
                assert row is not None
                return row

            async def is_member() -> bool:
                return await session_crud.is_course_member(
                    db, user_id=student.id, course_id=course.id
                )

            async def rejoin() -> None:
                joined = await courses_service.join_course(
                    db, student_row, CourseJoinRequest(invite_code=invite)
                )
                assert joined.message == "Joined course"

            first = await membership()
            first_id, first_joined_at = first.id, first.joined_at

            await courses_service.leave_course(db, student_row, course.id)
            assert (await membership()).left_at is not None
            assert await is_member() is False

            await rejoin()
            rejoined = await membership()
            assert rejoined.id == first_id
            assert rejoined.left_at is None
            assert rejoined.joined_at > first_joined_at
            assert await is_member() is True

            await courses_service.remove_course_student(
                db, teacher, course.id, student.id
            )
            assert await is_member() is False

            await rejoin()
            assert (await membership()).left_at is None
            assert await is_member() is True

    asyncio.run(_run())
