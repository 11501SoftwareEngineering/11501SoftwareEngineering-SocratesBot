"""Integration: admin console aggregate queries against real PostgreSQL."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, update

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import SessionStatus, UserRole
from app.core.migration import run_migrations
from app.crud import admin_console as admin_crud
from app.crud import course as course_crud
from app.crud import user as user_crud
from app.models.course import Course, CourseMembership
from app.models.session import Session
from app.models.topic import Topic
from app.models.user import User


@pytest.mark.integration
def test_admin_console_queries() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        suffix = uuid.uuid4().hex[:10]

        async with AsyncSessionLocal() as db:
            teacher = await user_crud.create_user(
                db,
                account_id=f"adm-q-t-{suffix}",
                name=f"Admin Query Teacher {suffix}",
                password="password1",
                role=UserRole.TEACHER,
            )
            teacher_id = teacher.id
            stay = await user_crud.create_user(
                db,
                account_id=f"adm-q-s1-{suffix}",
                name="Stays",
                password="password1",
            )
            stay_id = stay.id
            left = await user_crud.create_user(
                db,
                account_id=f"adm-q-s2-{suffix}",
                name="Leaves",
                password="password1",
            )
            left_id = left.id
            course = await course_crud.create_course_with_instructor(
                db,
                name=f"Admin Query Course {suffix}",
                description="desc",
                created_by=teacher_id,
                invitation_code=f"Q{suffix[:7]}".upper(),
            )
            course_id = course.id
            for student_id in (stay_id, left_id):
                await course_crud.add_student_membership(
                    db, course_id=course_id, user_id=student_id
                )
            await db.execute(
                update(CourseMembership)
                .where(CourseMembership.user_id == left_id)
                .values(left_at=datetime.now(UTC))
            )
            topic = Topic(course_id=course_id, created_by=teacher_id, title="T1")
            db.add(topic)
            await db.flush()
            db.add(
                Session(
                    topic_id=topic.id,
                    user_id=stay_id,
                    status=SessionStatus.IN_PROGRESS.value,
                )
            )
            await db.commit()

            # Users: keyword search escapes LIKE wildcards; tabs split roles.
            rows, total, counts = await admin_crud.list_users(
                db,
                category="USER",
                super_admin_accounts=[],
                q=f"adm-q-s1-{suffix}",
                offset=0,
                limit=10,
            )
            assert total == 1
            assert rows[0].id == stay_id
            assert rows[0].course_count == 1
            assert counts == {"USER": 1, "TEACHER": 0, "ADMIN": 0}
            _, wildcard_total, _ = await admin_crud.list_users(
                db,
                category="USER",
                super_admin_accounts=[],
                q="%",
                offset=0,
                limit=10,
            )
            assert wildcard_total == 0
            rows, total, counts = await admin_crud.list_users(
                db,
                category="TEACHER",
                super_admin_accounts=[],
                q=suffix,
                offset=0,
                limit=10,
            )
            assert [r.id for r in rows] == [teacher_id]
            assert rows[0].course_count == 1
            assert counts == {"USER": 2, "TEACHER": 1, "ADMIN": 0}
            # A config-elevated account moves from its DB role to ADMIN only.
            teacher_account = f"adm-q-t-{suffix}"
            rows, total, counts = await admin_crud.list_users(
                db,
                category="ADMIN",
                super_admin_accounts=[teacher_account],
                q=suffix,
                offset=0,
                limit=10,
            )
            assert [r.id for r in rows] == [teacher_id]
            assert counts == {"USER": 2, "TEACHER": 0, "ADMIN": 1}

            assert (
                await admin_crud.update_user_name(db, stay_id, "Renamed") == "Renamed"
            )
            assert await admin_crud.update_user_name(db, uuid.uuid4(), "X") is None
            renamed = await admin_crud.get_user(db, stay_id)
            assert renamed is not None
            assert renamed.name == "Renamed"

            left_row = await admin_crud.get_user(db, left_id)
            assert left_row is not None
            assert left_row.course_count == 0

            courses = await admin_crud.list_user_courses(db, left_id)
            assert len(courses) == 1
            assert courses[0].left_at is not None
            taught = await admin_crud.list_user_courses(db, teacher_id)
            assert [c.course_role for c in taught] == [UserRole.TEACHER.value]

            # Courses: active students only, instructors and topics counted.
            course_rows, total = await admin_crud.list_courses(
                db, q=f"Admin Query Course {suffix}", offset=0, limit=10
            )
            assert total == 1
            row = course_rows[0]
            assert row.student_count == 1
            assert row.topic_count == 1
            assert row.creator.id == teacher_id
            assert [p.id for p in row.instructors] == [teacher_id]

            detail = await admin_crud.get_course(db, course_id)
            assert detail is not None
            assert detail.invitation_code == f"Q{suffix[:7]}".upper()
            members = await admin_crud.list_course_members(db, course_id)
            # Members who left are hidden from the course's member list.
            assert [m.user.id for m in members] == [stay_id]
            topics = await admin_crud.list_course_topics(db, course_id)
            assert [(t.title, t.session_count) for t in topics] == [("T1", 1)]
            assert await admin_crud.get_course(db, uuid.uuid4()) is None

            start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0)
            events = await admin_crud.list_ai_usage_events(
                db, start=start, end=datetime.now(UTC)
            )
            assert isinstance(events, list)
            people = await admin_crud.get_people(db, [teacher_id, uuid.uuid4()])
            assert list(people) == [teacher_id]
            assert people[teacher_id].account_id == f"adm-q-t-{suffix}"

            # Course delete cascades memberships, topics and sessions.
            await db.execute(delete(Course).where(Course.id == course_id))
            await db.execute(
                delete(User).where(User.id.in_([teacher_id, stay_id, left_id]))
            )
            await db.commit()
        # Drop pooled connections bound to this event loop.
        await engine.dispose()

    asyncio.run(_run())
