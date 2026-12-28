"""Integration: a student outside the course cannot use its dialogues or AI key."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud import course as course_crud
from app.crud import message as message_crud
from app.crud import report as report_crud
from app.models.course import CourseMembership
from app.models.session import Session
from app.models.user import User
from app.services import dialogue, lookup, report_runner, reports
from tests.integration.test_session_crud import (
    create_course_and_topic,
    create_student,
    session_test_db,
)

pytestmark = pytest.mark.integration

_Call = Callable[[AsyncSession, AsyncMock, UUID, UUID], Awaitable[object]]

_CALLS: dict[str, _Call] = {
    "history": lambda db, _client, user_id, session_id: dialogue.read_history(
        db, user_id=user_id, session_id=session_id
    ),
    "reply": lambda db, client, user_id, session_id: dialogue.send_reply(
        db,
        client,
        user_id=user_id,
        session_id=session_id,
        content="A reason",
        request_id=uuid4(),
    ),
    "end": lambda db, _client, user_id, session_id: dialogue.end_dialogue(
        db, user_id=user_id, session_id=session_id, action="abandon"
    ),
    "lookups": lambda db, _client, user_id, session_id: lookup.read_lookups(
        db, user_id=user_id, session_id=session_id
    ),
    "ask lookup": lambda db, client, user_id, session_id: lookup.ask_lookup(
        db,
        client,
        user_id=user_id,
        session_id=session_id,
        content="What is this?",
        quote=None,
        request_id=uuid4(),
    ),
    "read report": lambda db, _client, user_id, session_id: reports.read_student_report(
        db, user_id=user_id, session_id=session_id
    ),
    "start report": lambda db, _client, user_id, session_id: (
        reports.start_student_report(db, user_id=user_id, session_id=session_id)
    ),
}


async def _joined_dialogue(
    db: AsyncSession, *, outcome: str = "open"
) -> tuple[CourseMembership, Session]:
    course, topic = await create_course_and_topic(db, stage="conversation")
    student = await create_student(db)
    membership = CourseMembership(
        course_id=course.id, user_id=student.id, role="STUDENT"
    )
    session = Session(topic_id=topic.id, user_id=student.id, outcome=outcome)
    db.add_all([membership, session])
    await db.commit()
    return membership, session


async def _exclude(db: AsyncSession, membership: CourseMembership, how: str) -> None:
    if how == "removed":
        assert await course_crud.soft_delete_student_membership_by_ids(
            db, course_id=membership.course_id, user_id=membership.user_id
        )
    elif how == "blacklisted":
        await course_crud.blacklist_membership(
            db, membership, blocked_by=membership.user_id
        )
    else:
        membership.role = "TA"
    await db.commit()


@pytest.mark.parametrize("how", ["removed", "blacklisted", "made a TA"])
@pytest.mark.parametrize("name", _CALLS)
def test_excluded_student_gets_404_and_no_model_call(name: str, how: str) -> None:
    async def run() -> None:
        async with session_test_db() as db:
            membership, session = await _joined_dialogue(db)
            client = AsyncMock()
            await _exclude(db, membership, how)

            with pytest.raises(HTTPException) as caught:
                await _CALLS[name](db, client, session.user_id, session.id)

            assert caught.value.status_code == 404
            assert caught.value.detail == "Session not found"
            assert client.mock_calls == []

    asyncio.run(run())


def test_student_who_rejoins_gets_the_dialogue_back() -> None:
    async def run() -> None:
        async with session_test_db() as db:
            membership, session = await _joined_dialogue(db)
            ids = {"user_id": session.user_id, "session_id": session.id}
            assert await message_crud.load_owned_dialogue(db, **ids) is not None
            assert await report_crud.owned_session(db, **ids) is not None

            membership.left_at = datetime.now(UTC)
            await db.commit()
            assert await message_crud.load_owned_dialogue(db, **ids) is None
            assert await report_crud.owned_session(db, **ids) is None

            membership.left_at = None
            await db.commit()
            assert await message_crud.load_owned_dialogue(db, **ids) is not None
            assert await report_crud.owned_session(db, **ids) is not None

    asyncio.run(run())


def test_teacher_can_still_generate_a_removed_students_report(monkeypatch) -> None:
    monkeypatch.setattr(report_runner, "schedule", lambda _attempt_id: None)

    async def run() -> None:
        async with session_test_db() as db:
            membership, session = await _joined_dialogue(db, outcome="completed")
            await _exclude(db, membership, "removed")
            monkeypatch.setattr(
                course_crud, "is_course_instructor", AsyncMock(return_value=True)
            )
            teacher = User(id=uuid4(), role="TEACHER")

            result = await reports.start_teacher_retry(
                db, teacher=teacher, topic_id=session.topic_id, session_id=session.id
            )
            assert result["report_status"] == "pending"

            attempt = (await report_crud.list_for_session(db, session.id))[-1]
            await report_crud.mark_processing(db, attempt.id)
            task_db = AsyncMock()
            task_db.__aenter__.return_value = db
            task_db.__aexit__.return_value = False
            monkeypatch.setattr(report_runner, "AsyncSessionLocal", lambda: task_db)
            source = await report_runner._source(attempt.id, session.id, None)
            assert source

    asyncio.run(run())
