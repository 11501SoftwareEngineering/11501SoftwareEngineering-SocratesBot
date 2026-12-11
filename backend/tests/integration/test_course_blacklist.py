"""Integration: blacklist a student, keep them out, lift the blacklist."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import CourseRole, UserRole
from app.core.migration import run_migrations
from app.crud import course as course_crud
from app.crud import session as session_crud
from app.crud import user as user_crud
from app.models.course import CourseMembership
from app.models.user import User
from app.schemas.course import (
    CourseBlacklistAddRequest,
    CourseJoinRequest,
    TaAssignRequest,
)
from app.services import courses as courses_service
from app.services.course_invites import generate_invite_code


async def _setup_course(
    db: AsyncSession, prefix: str
) -> tuple[User, User, uuid.UUID, str]:
    """Create a teacher, a student and a course the student has joined."""
    suffix = uuid.uuid4().hex[:10]
    teacher = await user_crud.create_user(
        db,
        account_id=f"{prefix}-t-{suffix}",
        name="Block Teacher",
        password="password1",
        role=UserRole.TEACHER,
    )
    student = await user_crud.create_user(
        db,
        account_id=f"{prefix}-s-{suffix}",
        name="Block Student",
        password="password1",
        role=UserRole.USER,
    )
    invite = generate_invite_code()
    course = await course_crud.create_course_with_instructor(
        db,
        name="Block Course",
        description=None,
        created_by=teacher.id,
        invitation_code=invite,
    )
    course_id = uuid.UUID(str(course.id))
    await course_crud.add_student_membership(
        db, course_id=course_id, user_id=student.id
    )
    await db.commit()
    return teacher, student, course_id, invite


async def _membership(
    db: AsyncSession, *, course_id: uuid.UUID, user_id: uuid.UUID
) -> CourseMembership:
    membership = await db.scalar(
        select(CourseMembership)
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.user_id == user_id,
        )
        .execution_options(populate_existing=True)
    )
    assert membership is not None
    return membership


async def _block(
    db: AsyncSession, teacher: User, course_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    await courses_service.add_course_blacklist(
        db, teacher, course_id, CourseBlacklistAddRequest(user_id=user_id)
    )


@pytest.mark.integration
def test_blacklisting_an_active_student_removes_them_until_lifted() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            teacher, student, course_id, invite = await _setup_course(db, "bl-flow")

            await _block(db, teacher, course_id, student.id)

            blocked = await _membership(db, course_id=course_id, user_id=student.id)
            assert blocked.left_at is not None
            assert blocked.blocked_at is not None
            assert blocked.blocked_by == teacher.id
            students = await courses_service.list_course_members(
                db, teacher, course_id, CourseRole.STUDENT
            )
            assert student.id not in [member.user_id for member in students]
            assert not await session_crud.is_course_member(
                db, user_id=student.id, course_id=course_id
            )
            with pytest.raises(HTTPException) as exc_info:
                await courses_service.get_course(db, student, course_id)
            assert exc_info.value.status_code == 404
            with pytest.raises(HTTPException) as exc_info:
                await courses_service.join_course(
                    db, student, CourseJoinRequest(invite_code=invite)
                )
            assert exc_info.value.status_code == 400
            assert exc_info.value.detail == "Blacklisted from this course"
            assert not await session_crud.is_course_member(
                db, user_id=student.id, course_id=course_id
            )

            first_blocked_at = blocked.blocked_at
            first_left_at = blocked.left_at
            await _block(db, teacher, course_id, student.id)
            again = await _membership(db, course_id=course_id, user_id=student.id)
            assert again.blocked_at == first_blocked_at
            assert again.blocked_by == teacher.id
            assert again.left_at == first_left_at

            await courses_service.remove_course_blacklist(
                db, teacher, course_id, student.id
            )
            lifted = await _membership(db, course_id=course_id, user_id=student.id)
            assert lifted.blocked_at is None
            assert lifted.blocked_by is None
            assert lifted.left_at == first_left_at

            await courses_service.remove_course_blacklist(
                db, teacher, course_id, student.id
            )
            unchanged = await _membership(db, course_id=course_id, user_id=student.id)
            assert unchanged.blocked_at is None
            assert unchanged.left_at == first_left_at

            joined = await courses_service.join_course(
                db, student, CourseJoinRequest(invite_code=invite)
            )
            assert joined.message == "Joined course"
            rejoined = await _membership(db, course_id=course_id, user_id=student.id)
            assert rejoined.left_at is None
            assert rejoined.blocked_at is None
            assert await session_crud.is_course_member(
                db, user_id=student.id, course_id=course_id
            )

    asyncio.run(_run())


@pytest.mark.integration
def test_blacklisting_a_student_who_left_keeps_left_at() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            teacher, student, course_id, _ = await _setup_course(db, "bl-left")
            await courses_service.leave_course(db, student, course_id)
            left_at = (
                await _membership(db, course_id=course_id, user_id=student.id)
            ).left_at
            assert left_at is not None

            await _block(db, teacher, course_id, student.id)

            blocked = await _membership(db, course_id=course_id, user_id=student.id)
            assert blocked.left_at == left_at
            assert blocked.blocked_at is not None
            assert blocked.blocked_by == teacher.id

    asyncio.run(_run())


@pytest.mark.integration
def test_blacklist_rejects_strangers_tas_and_other_teachers() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            teacher, student, course_id, _ = await _setup_course(db, "bl-reject")
            other_teacher = await user_crud.create_user(
                db,
                account_id=f"bl-other-{uuid.uuid4().hex[:10]}",
                name="Other Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            await db.commit()

            with pytest.raises(HTTPException) as exc_info:
                await _block(db, teacher, course_id, uuid.uuid4())
            assert exc_info.value.status_code == 404
            assert exc_info.value.detail == "Student not found"

            with pytest.raises(HTTPException) as exc_info:
                await _block(db, other_teacher, course_id, student.id)
            assert exc_info.value.status_code == 403
            with pytest.raises(HTTPException) as exc_info:
                await courses_service.remove_course_blacklist(
                    db, other_teacher, course_id, student.id
                )
            assert exc_info.value.status_code == 403
            assert (
                await _membership(db, course_id=course_id, user_id=student.id)
            ).blocked_at is None

            await courses_service.assign_course_ta(
                db, teacher, course_id, TaAssignRequest(account_id=student.account_id)
            )
            with pytest.raises(HTTPException) as exc_info:
                await _block(db, teacher, course_id, student.id)
            assert exc_info.value.status_code == 400
            assert exc_info.value.detail == "Only students can be blacklisted"
            ta = await _membership(db, course_id=course_id, user_id=student.id)
            assert ta.role == "TA"
            assert ta.left_at is None
            assert ta.blocked_at is None

    asyncio.run(_run())


@pytest.mark.integration
def test_blacklisted_student_cannot_become_ta_until_unblocked() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            teacher, student, course_id, _ = await _setup_course(db, "bl-ta")
            await _block(db, teacher, course_id, student.id)
            blocked = await _membership(db, course_id=course_id, user_id=student.id)
            blocked_at, left_at = blocked.blocked_at, blocked.left_at

            for check in (True, False):
                with pytest.raises(HTTPException) as exc_info:
                    await courses_service.assign_course_ta(
                        db,
                        teacher,
                        course_id,
                        TaAssignRequest(account_id=student.account_id, check=check),
                    )
                assert exc_info.value.status_code == 400
                assert (
                    exc_info.value.detail
                    == "User is blacklisted; unblock before assigning as TA"
                )
            still_blocked = await _membership(
                db, course_id=course_id, user_id=student.id
            )
            assert still_blocked.role == "STUDENT"
            assert still_blocked.blocked_at == blocked_at
            assert still_blocked.left_at == left_at

            await courses_service.remove_course_blacklist(
                db, teacher, course_id, student.id
            )
            assigned = await courses_service.assign_course_ta(
                db, teacher, course_id, TaAssignRequest(account_id=student.account_id)
            )
            assert assigned.message == "TA assigned"
            ta = await _membership(db, course_id=course_id, user_id=student.id)
            assert ta.role == "TA"
            assert ta.left_at is None

    asyncio.run(_run())


@pytest.mark.integration
def test_blacklist_lists_the_teachers_courses_and_filters_by_course() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            teacher, first, course_a, _ = await _setup_course(db, "bl-list-a")
            course = await course_crud.create_course_with_instructor(
                db,
                name="Second Course",
                description=None,
                created_by=teacher.id,
                invitation_code=generate_invite_code(),
            )
            course_b = uuid.UUID(str(course.id))
            second = await user_crud.create_user(
                db,
                account_id=f"bl-list-b-{uuid.uuid4().hex[:10]}",
                name="Second Student",
                password="password1",
                role=UserRole.USER,
            )
            for user_id in (first.id, second.id):
                await course_crud.add_student_membership(
                    db, course_id=course_b, user_id=user_id
                )
            other_teacher, other_student, course_c, _ = await _setup_course(
                db, "bl-list-c"
            )

            await _block(db, teacher, course_a, first.id)
            await _block(db, teacher, course_b, second.id)
            await _block(db, other_teacher, course_c, other_student.id)

            listed = await courses_service.list_course_blacklist(db, teacher, None)
            assert [(item.course_id, item.user_id) for item in listed] == [
                (course_b, second.id),
                (course_a, first.id),
            ]
            assert listed[0].course_name == "Second Course"
            assert listed[0].account_id == second.account_id
            assert listed[0].blocked_by == teacher.id

            only_a = await courses_service.list_course_blacklist(db, teacher, course_a)
            assert [(item.course_id, item.user_id) for item in only_a] == [
                (course_a, first.id)
            ]
            for course_id in (course_c, uuid.uuid4()):
                with pytest.raises(HTTPException) as exc_info:
                    await courses_service.list_course_blacklist(db, teacher, course_id)
                assert exc_info.value.status_code == 404
                assert exc_info.value.detail == "Course not found"

            await courses_service.remove_course_blacklist(
                db, teacher, course_a, first.id
            )
            listed = await courses_service.list_course_blacklist(db, teacher, None)
            assert [item.user_id for item in listed] == [second.id]

    asyncio.run(_run())
