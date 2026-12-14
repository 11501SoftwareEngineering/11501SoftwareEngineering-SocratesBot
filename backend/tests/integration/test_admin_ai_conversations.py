"""Integration: AI calls linked to conversations, raw payloads and retention."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import SessionStatus, UserRole
from app.core.migration import run_migrations
from app.crud import admin_console as admin_crud
from app.crud import course as course_crud
from app.crud import user as user_crud
from app.models.ai_usage import AiUsageEvent, AiUsagePayload
from app.models.course import Course
from app.models.lookup_message import LookupMessage
from app.models.message import DialogueMessage
from app.models.session import Session
from app.models.topic import Topic
from app.models.user import User
from app.services import ai_usage

PROVIDER_BODY = {
    "id": "gen-1-abc",
    "choices": [{"finish_reason": "stop", "message": {"content": "Why?"}}],
    "usage": {"total_tokens": 12, "cost": 0.001},
}


@pytest.mark.integration
def test_ai_calls_link_to_conversations_and_keep_payloads() -> None:
    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        suffix = uuid.uuid4().hex[:10]

        async with AsyncSessionLocal() as db:
            teacher = await user_crud.create_user(
                db,
                account_id=f"adm-c-t-{suffix}",
                name="Conversation Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            student = await user_crud.create_user(
                db,
                account_id=f"adm-c-s-{suffix}",
                name="Conversation Student",
                password="password1",
            )
            teacher_id, student_id = teacher.id, student.id
            course = await course_crud.create_course_with_instructor(
                db,
                name=f"Conversation Course {suffix}",
                description="desc",
                created_by=teacher_id,
                invitation_code=f"C{suffix[:7]}".upper(),
            )
            course_id = course.id
            topic = Topic(
                course_id=course_id, created_by=teacher_id, title="Who decides"
            )
            db.add(topic)
            await db.flush()
            session = Session(
                topic_id=topic.id,
                user_id=student_id,
                status=SessionStatus.IN_PROGRESS.value,
            )
            db.add(session)
            await db.flush()
            topic_id, session_id = topic.id, session.id
            # Like save_exchange: one transaction, explicitly increasing times.
            at = datetime.now(UTC)
            db.add_all(
                [
                    DialogueMessage(
                        session_id=session_id,
                        sender="ai",
                        content="Why?",
                        created_at=at,
                    ),
                    DialogueMessage(
                        session_id=session_id,
                        sender="student",
                        content="Because.",
                        created_at=at + timedelta(microseconds=1),
                    ),
                    LookupMessage(
                        session_id=session_id,
                        sender="student",
                        content="What is a reason?",
                        quote="Why?",
                    ),
                ]
            )
            await db.commit()

        key = ai_usage.AttributedKey(
            "fake-attempt-credential",
            teacher_id,
            "teacher",
            course_id,
            topic_id=topic_id,
            session_id=session_id,
        )
        event_id = await ai_usage.begin(key, "dialogue_reply", "test-model")
        await ai_usage.finish(
            event_id,
            httpx.Response(200, json=PROVIDER_BODY),
            latency_ms=100,
            request_payload={
                "model": "test-model",
                "messages": [
                    {"role": "user", "content": "Because. fake-attempt-credential"}
                ],
            },
            secret="fake-attempt-credential",
        )
        # A design call made before its activity existed gets linked afterwards.
        setup_key = ai_usage.AttributedKey("sk-x", teacher_id, "server", course_id)

        async def create_activity() -> uuid.UUID | None:
            created = await ai_usage.begin(setup_key, "inquiry_setup", "test-model")
            await ai_usage.attach_topic(topic_id)
            return created

        setup_id = await asyncio.create_task(create_activity())

        try:
            async with AsyncSessionLocal() as db:
                found = await admin_crud.get_ai_event(db, event_id)
                assert found is not None
                row, payload = found
                assert (row.topic_id, row.topic_title) == (topic_id, "Who decides")
                assert row.session_id == session_id and row.has_payload is True
                assert payload is not None
                assert "fake-attempt-credential" not in str(payload.request_json)
                assert "Because." in str(payload.request_json)
                assert "gen-1-abc" in payload.response_text
                assert payload.response_truncated is False

                setup_row = await db.get(AiUsageEvent, setup_id)
                assert setup_row.topic_id == topic_id
                assert setup_row.session_id is None

                filtered, stats = await admin_crud.list_ai_events(
                    db,
                    start=None,
                    end=None,
                    teacher_id=None,
                    status=None,
                    stage=None,
                    offset=0,
                    limit=10,
                    topic_id=topic_id,
                )
                assert {e.id for e in filtered} == {event_id, setup_id}
                by_session, _ = await admin_crud.list_ai_events(
                    db,
                    start=None,
                    end=None,
                    teacher_id=None,
                    status=None,
                    stage=None,
                    offset=0,
                    limit=10,
                    session_id=session_id,
                )
                assert [e.id for e in by_session] == [event_id]
                assert stats.request_count == 2

                detail = await admin_crud.get_session(db, session_id)
                assert detail is not None
                assert detail.student_account_id == f"adm-c-s-{suffix}"
                assert (detail.course_id, detail.topic_title) == (
                    course_id,
                    "Who decides",
                )
                messages = await admin_crud.list_session_messages(db, session_id)
                assert [m.content for m in messages] == ["Why?", "Because."]
                lookups = await admin_crud.list_session_lookups(db, session_id)
                assert [(m.content, m.quote) for m in lookups] == [
                    ("What is a reason?", "Why?")
                ]
                events = await admin_crud.list_session_ai_events(db, session_id)
                assert [e.id for e in events] == [event_id]
                assert await admin_crud.get_session(db, uuid.uuid4()) is None

                # Retention removes the payload but keeps the usage row.
                await db.execute(
                    update(AiUsagePayload)
                    .where(AiUsagePayload.event_id == event_id)
                    .values(created_at=datetime.now(UTC) - timedelta(days=31))
                )
                await db.commit()
            assert await ai_usage.delete_expired_payloads() >= 1
            async with AsyncSessionLocal() as db:
                row, payload = await admin_crud.get_ai_event(db, event_id)
                assert payload is None and row.has_payload is False

                # Deleting the conversation keeps the call, unlinked.
                await db.execute(delete(Session).where(Session.id == session_id))
                await db.commit()
                kept = await db.get(AiUsageEvent, event_id)
                await db.refresh(kept)
                assert kept.session_id is None and kept.topic_id == topic_id
        finally:
            async with AsyncSessionLocal() as db:
                await db.execute(
                    delete(AiUsageEvent).where(AiUsageEvent.teacher_id == teacher_id)
                )
                remaining = await db.scalars(
                    select(AiUsagePayload.event_id).where(
                        AiUsagePayload.event_id.in_([event_id, setup_id])
                    )
                )
                assert list(remaining) == []
                await db.execute(delete(Course).where(Course.id == course_id))
                await db.execute(
                    delete(User).where(User.id.in_([teacher_id, student_id]))
                )
                await db.commit()
            await engine.dispose()

    asyncio.run(_run())
