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
