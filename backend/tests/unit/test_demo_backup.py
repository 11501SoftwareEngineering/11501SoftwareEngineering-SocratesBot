"""Unit tests for demo_backup production and development import behavior."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.enums import UserRole
from app.models.course import Course, CourseInstructor, CourseMembership
from app.models.topic import Topic
from scripts import demo_backup


class _FakeSession:
    def __init__(self, *, courses=None, topics=None, memberships=None) -> None:
        self._courses = dict(courses or {})
        self._topics = dict(topics or {})
        self._memberships = dict(memberships or {})
        self.added: list[object] = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, model, key):
        if model is Course:
            return self._courses.get(key)
        if model is Topic:
            return self._topics.get(key)
        return None

    async def scalar(self, statement):
        # Extract (course_id, user_id) from the WHERE clause parameters.
        compiled = statement.compile()
        values = list(compiled.params.values())
        return self._memberships.get((values[0], values[1]))

    def add(self, obj) -> None:
        self.added.append(obj)
        if isinstance(obj, Course):
            self._courses[obj.id] = obj
        elif isinstance(obj, Topic):
            self._topics[obj.id] = obj
        elif isinstance(obj, CourseMembership):
            self._memberships[(obj.course_id, obj.user_id)] = obj

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.committed = True


def _sample_courses():
    json_path = Path(__file__).resolve().parents[2] / "demo_topics.json"
    return demo_backup.load(json_path)


def test_load_demo_topics_has_three_courses_and_eight_topics() -> None:
    courses = _sample_courses()
    assert len(courses) == 3
    assert sum(len(topics) for _, _, topics in courses.values()) == 8


def test_build_parser_accepts_production_flags() -> None:
    parser = demo_backup.build_parser()
    args = parser.parse_args(
        [
            "--allow-production",
            "--teacher",
            "prof-lin",
            "--student",
            "stu-1",
            "--student",
            "stu-2",
        ]
    )
    assert args.allow_production is True
    assert args.teacher == "prof-lin"
    assert args.students == ["stu-1", "stu-2"]


def test_restore_rejects_production_without_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "production")
    seed_auth = AsyncMock()
    monkeypatch.setattr(demo_backup, "seed_auth", seed_auth)

    with pytest.raises(ValueError, match="--allow-production"):
        asyncio.run(demo_backup.restore(_sample_courses(), "prof-lin"))

    seed_auth.assert_not_awaited()


def test_restore_production_requires_explicit_teacher(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "production")
    seed_auth = AsyncMock()
    monkeypatch.setattr(demo_backup, "seed_auth", seed_auth)

    with pytest.raises(ValueError, match="--teacher"):
        asyncio.run(
            demo_backup.restore(_sample_courses(), None, None, allow_production=True)
        )

    seed_auth.assert_not_awaited()


def test_restore_production_never_calls_seed_auth_even_for_dev_account_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "production")
    session = _FakeSession()
    monkeypatch.setattr(demo_backup, "AsyncSessionLocal", lambda: session)
    seed_auth = AsyncMock()
    monkeypatch.setattr(demo_backup, "seed_auth", seed_auth)
    monkeypatch.setattr(
        demo_backup, "get_user_by_account", AsyncMock(return_value=None)
    )

    with pytest.raises(ValueError, match="找不到教師帳號"):
        asyncio.run(
            demo_backup.restore(
                _sample_courses(),
                "dev-teacher",
                ["dev-student"],
                allow_production=True,
            )
        )

    seed_auth.assert_not_awaited()


def test_restore_production_creates_courses_without_students_and_prints_invite_code(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "production")
    session = _FakeSession()
    monkeypatch.setattr(demo_backup, "AsyncSessionLocal", lambda: session)
    seed_auth = AsyncMock()
    monkeypatch.setattr(demo_backup, "seed_auth", seed_auth)

    teacher = SimpleNamespace(
        id=uuid4(), account_id="prof-lin", role=UserRole.TEACHER.value
    )
    monkeypatch.setattr(
        demo_backup, "get_user_by_account", AsyncMock(return_value=teacher)
    )
    monkeypatch.setattr(
        demo_backup,
        "effective_default_model",
        AsyncMock(return_value="openai/gpt-6-luna"),
    )
    monkeypatch.setattr(demo_backup, "generate_invite_code", lambda: "DEMO1234")
    record_change = AsyncMock()
    monkeypatch.setattr(demo_backup.topic_crud, "record_inquiry_change", record_change)

    asyncio.run(
        demo_backup.restore(_sample_courses(), "prof-lin", None, allow_production=True)
    )

    seed_auth.assert_not_awaited()
    assert session.committed is True
    assert len([x for x in session.added if isinstance(x, Course)]) == 3
    assert len([x for x in session.added if isinstance(x, CourseInstructor)]) == 3
    assert len([x for x in session.added if isinstance(x, CourseMembership)]) == 0
    assert len([x for x in session.added if isinstance(x, Topic)]) == 8
    assert record_change.await_count == 8

    output = capsys.readouterr().out
    assert "邀請碼 DEMO1234" in output


def test_restore_production_enrolls_multiple_students_and_skips_blocked_on_rerun(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "production")
    teacher = SimpleNamespace(
        id=uuid4(), account_id="prof-lin", role=UserRole.TEACHER.value
    )
    stu1 = SimpleNamespace(id=uuid4(), account_id="stu-1", role=UserRole.USER.value)
    stu2 = SimpleNamespace(id=uuid4(), account_id="stu-2", role=UserRole.USER.value)

    courses = _sample_courses()
    first_course_key = next(iter(courses))
    first_course_name, _, _ = courses[first_course_key]
    first_course_id = demo_backup.uuid5(
        demo_backup.NAMESPACE, f"{teacher.id}:{first_course_key}"
    )
    existing_course = Course(
        id=first_course_id,
        created_by=teacher.id,
        name=first_course_name,
        description="existing",
        invitation_code="EXIST001",
    )
    blocked_membership = MagicMock(left_at=None, blocked_at="2026-12-29T00:00:00Z")

    session = _FakeSession(
        courses={first_course_id: existing_course},
        memberships={(first_course_id, stu2.id): blocked_membership},
    )
    monkeypatch.setattr(demo_backup, "AsyncSessionLocal", lambda: session)
    monkeypatch.setattr(demo_backup, "seed_auth", AsyncMock())

    users = {"prof-lin": teacher, "stu-1": stu1, "stu-2": stu2}
    monkeypatch.setattr(
        demo_backup,
        "get_user_by_account",
        AsyncMock(side_effect=lambda _db, acc: users.get(acc)),
    )
    monkeypatch.setattr(
        demo_backup,
        "effective_default_model",
        AsyncMock(return_value="openai/gpt-6-luna"),
    )
    monkeypatch.setattr(demo_backup.topic_crud, "record_inquiry_change", AsyncMock())

    asyncio.run(
        demo_backup.restore(
            courses,
            "prof-lin",
            ["stu-1", "stu-2", "stu-1"],
            allow_production=True,
        )
    )

    memberships_added = [x for x in session.added if isinstance(x, CourseMembership)]
    # 3 courses * 2 students minus 1 blocked existing membership = 5 new memberships
    assert len(memberships_added) == 5
    output = capsys.readouterr().out
    assert "略過已離開或停權的學生 stu-2" in output


def test_restore_development_defaults_seed_dev_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "development")
    session = _FakeSession()
    monkeypatch.setattr(demo_backup, "AsyncSessionLocal", lambda: session)
    seed_auth = AsyncMock()
    monkeypatch.setattr(demo_backup, "seed_auth", seed_auth)

    teacher = SimpleNamespace(
        id=uuid4(), account_id="dev-teacher", role=UserRole.TEACHER.value
    )
    student = SimpleNamespace(
        id=uuid4(), account_id="dev-student", role=UserRole.USER.value
    )
    users = {"dev-teacher": teacher, "dev-student": student}
    monkeypatch.setattr(
        demo_backup,
        "get_user_by_account",
        AsyncMock(side_effect=lambda _db, acc: users.get(acc)),
    )
    monkeypatch.setattr(
        demo_backup,
        "effective_default_model",
        AsyncMock(return_value="openai/gpt-6-luna"),
    )
    monkeypatch.setattr(demo_backup.topic_crud, "record_inquiry_change", AsyncMock())

    asyncio.run(demo_backup.restore(_sample_courses()))

    seed_auth.assert_awaited_once_with(session)
    assert len([x for x in session.added if isinstance(x, CourseMembership)]) == 3
    assert session.committed is True


def test_restore_production_allows_multiple_teachers_to_import_same_courses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(demo_backup.settings, "APP_ENV", "production")
    session = _FakeSession()
    monkeypatch.setattr(demo_backup, "AsyncSessionLocal", lambda: session)
    monkeypatch.setattr(demo_backup, "seed_auth", AsyncMock())

    teacher_a = SimpleNamespace(
        id=uuid4(), account_id="prof-a", role=UserRole.TEACHER.value
    )
    teacher_b = SimpleNamespace(
        id=uuid4(), account_id="prof-b", role=UserRole.TEACHER.value
    )
    users = {"prof-a": teacher_a, "prof-b": teacher_b}
    monkeypatch.setattr(
        demo_backup,
        "get_user_by_account",
        AsyncMock(side_effect=lambda _db, acc: users.get(acc)),
    )
    monkeypatch.setattr(
        demo_backup,
        "effective_default_model",
        AsyncMock(return_value="openai/gpt-6-luna"),
    )
    monkeypatch.setattr(demo_backup.topic_crud, "record_inquiry_change", AsyncMock())

    courses = _sample_courses()
    asyncio.run(demo_backup.restore(courses, "prof-a", None, allow_production=True))
    asyncio.run(demo_backup.restore(courses, "prof-b", None, allow_production=True))

    assert len([x for x in session.added if isinstance(x, Course)]) == 6
    assert len([x for x in session.added if isinstance(x, Topic)]) == 16
