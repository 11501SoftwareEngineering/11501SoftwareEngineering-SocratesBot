"""Integration: admin console aggregate queries against real PostgreSQL."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, update

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import SessionStatus, UserRole
from app.core.migration import run_migrations
from app.crud import admin_console as admin_crud
from app.crud import course as course_crud
from app.crud import user as user_crud
from app.models.ai_usage import AiUsageEvent
from app.models.course import Course, CourseMembership
from app.models.session import Session
from app.models.teacher_api_key import TeacherApiKey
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

            stored = await admin_crud.update_user_name(db, stay_id, "Renamed")
            assert stored is not None
            assert (stored.id, stored.name) == (stay_id, "Renamed")
            assert await admin_crud.update_user_name(db, uuid.uuid4(), "X") is None
            assert await admin_crud.get_user(db, stay_id) == stored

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

            # AI usage: a fixed day in 2001 keeps other data out of the range.
            no_key = await user_crud.create_user(
                db,
                account_id=f"adm-q-t2-{suffix}",
                name="No Key Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            no_key_id = no_key.id
            db.add(
                TeacherApiKey(
                    user_id=teacher_id, ciphertext="x", masked_key="...", position=0
                )
            )
            day = datetime(2001, 3, 10, 2, tzinfo=UTC)  # 10:00 in Taipei

            def call(
                minutes, source, status, *, tokens=None, cost=None, stage="dialogue"
            ):
                return AiUsageEvent(
                    teacher_id=teacher_id,
                    course_id=course_id,
                    stage=stage,
                    task=f"{stage}_test",
                    model_id="m",
                    credential_source=source,
                    status=status,
                    error_reason="http_429" if status == "failed" else None,
                    started_at=day + timedelta(minutes=minutes),
                    total_tokens=tokens,
                    cost_usd=cost,
                )

            db.add_all(
                [
                    call(0, "server", "success", tokens=100, cost=Decimal("0.1")),
                    call(
                        1,
                        "teacher",
                        "success",
                        tokens=50,
                        cost=Decimal("0.05"),
                        stage="report",
                    ),
                    # Failed without usage and still running: totals stay known.
                    call(2, "server", "failed"),
                    call(3, "server", "pending"),
                ]
            )
            await db.commit()

            usage = {
                row.teacher_id: row
                for row in await admin_crud.list_ai_teacher_usage(
                    db,
                    start=datetime(2001, 3, 9, 16, tzinfo=UTC),
                    end=datetime(2001, 3, 10, 16, tzinfo=UTC),
                )
            }
            mine = usage[teacher_id]
            assert mine.api_key_configured is True
            # Tokens count every key; cost counts system-key calls only.
            assert (mine.request_count, mine.total_tokens) == (4, 150)
            assert mine.server_cost_usd == Decimal("0.1")
            assert (mine.failed_count, mine.completed_count) == (1, 3)
            assert mine.last_used_at == day + timedelta(minutes=3)
            idle = usage[no_key_id]
            assert idle.api_key_configured is False
            assert (idle.request_count, idle.server_cost_usd) == (0, 0)
            assert idle.last_used_at is None
            # Outside the range the teacher is still listed, with no usage.
            later = {
                row.teacher_id: row
                for row in await admin_crud.list_ai_teacher_usage(
                    db,
                    start=datetime(2001, 3, 10, 16, tzinfo=UTC),
                    end=None,
                )
            }
            assert later[teacher_id].request_count == 0

            events, stats = await admin_crud.list_ai_events(
                db,
                start=None,
                end=None,
                teacher_id=teacher_id,
                status=None,
                stage=None,
                offset=0,
                limit=2,
            )
            assert [e.started_at for e in events] == [
                day + timedelta(minutes=3),
                day + timedelta(minutes=2),
            ]
            assert events[0].course_name == f"Admin Query Course {suffix}"
            assert stats.request_count == 4
            assert (stats.teacher_tokens, stats.server_tokens) == (50, 100)
            failed, failed_stats = await admin_crud.list_ai_events(
                db,
                start=None,
                end=None,
                teacher_id=teacher_id,
                status="failed",
                stage="dialogue",
                offset=0,
                limit=10,
            )
            assert [e.error_reason for e in failed] == ["http_429"]
            assert (failed_stats.request_count, failed_stats.failed_count) == (1, 1)
            report, report_stats = await admin_crud.list_ai_events(
                db,
                start=None,
                end=None,
                teacher_id=teacher_id,
                status=None,
                stage="report",
                offset=0,
                limit=10,
            )
            assert len(report) == 1
            # Only an own-key call: its tokens count, its cost is not shown.
            assert (report_stats.teacher_tokens, report_stats.server_tokens) == (50, 0)
            assert report_stats.server_cost_usd == 0
            other_course, _ = await admin_crud.list_ai_events(
                db,
                start=None,
                end=None,
                teacher_id=teacher_id,
                course_id=uuid.uuid4(),
                status=None,
                stage=None,
                offset=0,
                limit=10,
            )
            assert other_course == []
            in_course, in_course_stats = await admin_crud.list_ai_events(
                db,
                start=None,
                end=None,
                teacher_id=None,
                course_id=course_id,
                status=None,
                stage=None,
                offset=0,
                limit=10,
            )
            assert len(in_course) == in_course_stats.request_count == 4
            people = await admin_crud.get_people(db, [teacher_id, uuid.uuid4()])
            assert list(people) == [teacher_id]
            assert people[teacher_id].account_id == f"adm-q-t-{suffix}"

            # Course delete cascades memberships, topics and sessions.
            await db.execute(delete(Course).where(Course.id == course_id))
            await db.execute(
                delete(User).where(
                    User.id.in_([teacher_id, no_key_id, stay_id, left_id])
                )
            )
            await db.commit()
        # Drop pooled connections bound to this event loop.
        await engine.dispose()

    asyncio.run(_run())
