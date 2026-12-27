"""Integration: the course list counts only the topics each viewer can open."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import TopicStage, UserRole
from app.core.migration import run_migrations
from app.crud import course as course_crud
from app.crud import user as user_crud
from app.models.topic import Topic


@pytest.mark.integration
def test_student_course_card_skips_setup_topics_but_teacher_and_ta_see_all() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            suffix = uuid.uuid4().hex[:10]
            teacher = await user_crud.create_user(
                db,
                account_id=f"count-t-{suffix}",
                name="Count Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            student = await user_crud.create_user(
                db,
                account_id=f"count-s-{suffix}",
                name="Count Student",
                password="password1",
                role=UserRole.USER,
            )
            ta = await user_crud.create_user(
                db,
                account_id=f"count-a-{suffix}",
                name="Count TA",
                password="password1",
                role=UserRole.USER,
            )
            course = await course_crud.create_course_with_instructor(
                db,
                name="Count Course",
                description=None,
                created_by=teacher.id,
                invitation_code=f"K{suffix[:7]}".upper(),
            )
            course_id = uuid.UUID(str(course.id))
            await course_crud.add_student_membership(
                db, course_id=course_id, user_id=student.id
            )
            await course_crud.add_ta_membership(
                db, course_id=course_id, user_id=ta.id, permissions=[]
            )
            for stage in (
                TopicStage.SETUP,
                TopicStage.CONVERSATION,
                TopicStage.SUMMARY,
            ):
                db.add(
                    Topic(
                        course_id=course_id,
                        created_by=teacher.id,
                        title=stage.value,
                        stage=stage.value,
                    )
                )
            await db.commit()

            async def topic_count_for(user_id: uuid.UUID) -> int:
                rows = await course_crud.list_my_course_rows(db, user_id)
                return next(row[2] for row in rows if row[0].id == course_id)

            assert await topic_count_for(teacher.id) == 3
            assert await topic_count_for(ta.id) == 3
            # The student can open only the conversation and summary topics.
            assert await topic_count_for(student.id) == 2

    asyncio.run(_run())


@pytest.mark.integration
def test_instructing_one_course_does_not_widen_topic_count_in_another() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()

        async with AsyncSessionLocal() as db:
            suffix = uuid.uuid4().hex[:10]
            dual = await user_crud.create_user(
                db,
                account_id=f"count-d-{suffix}",
                name="Count Dual Role",
                password="password1",
                role=UserRole.TEACHER,
            )
            other = await user_crud.create_user(
                db,
                account_id=f"count-o-{suffix}",
                name="Count Other Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            await course_crud.create_course_with_instructor(
                db,
                name="Dual Own Course",
                description=None,
                created_by=dual.id,
                invitation_code=f"D{suffix[:7]}".upper(),
            )
            foreign = await course_crud.create_course_with_instructor(
                db,
                name="Dual Foreign Course",
                description=None,
                created_by=other.id,
                invitation_code=f"F{suffix[:7]}".upper(),
            )
            foreign_id = uuid.UUID(str(foreign.id))
            await course_crud.add_student_membership(
                db, course_id=foreign_id, user_id=dual.id
            )
            for stage in (TopicStage.SETUP, TopicStage.CONVERSATION):
                db.add(
                    Topic(
                        course_id=foreign_id,
                        created_by=other.id,
                        title=stage.value,
                        stage=stage.value,
                    )
                )
            await db.commit()

            rows = await course_crud.list_my_course_rows(db, dual.id)
            foreign_row = next(row for row in rows if row[0].id == foreign_id)
            # As a student of the foreign course, only the conversation topic is visible.
            assert foreign_row[2] == 1

    asyncio.run(_run())
