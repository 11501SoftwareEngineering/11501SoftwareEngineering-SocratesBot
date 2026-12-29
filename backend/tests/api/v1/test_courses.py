"""Course API tests: create / list / get / update / join / leave / members / TAs."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, call
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.enums import TaPermission, UserRole
from app.core.yaml_config import yaml_config
from app.crud import course as course_crud
from app.services import courses as courses_service
from app.services.course_invites import INVITE_COLLISION_RETRIES
from tests.api.v1.conftest import FakeStore, bearer_from, seed_user


def _login_teacher(
    client: TestClient, store: FakeStore, account: str = "teacher1"
) -> tuple[str, object]:
    teacher = seed_user(
        store,
        account_id=account,
        name="Teacher One",
        role=UserRole.TEACHER,
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": "password1"},
    )
    assert login.status_code == 200
    return bearer_from(login), teacher


def test_courses_require_auth(auth_client: TestClient) -> None:
    assert auth_client.get("/api/v1/courses").status_code == 401


def test_non_teacher_cannot_create_course(
    auth_client: TestClient, store: FakeStore
) -> None:
    student = seed_user(store, account_id="student1")
    login = auth_client.post(
        "/api/v1/auth/login",
        json={"account_id": student.account_id, "password": "password1"},
    )
    assert login.status_code == 200
    response = auth_client.post(
        "/api/v1/courses",
        headers={"Authorization": bearer_from(login)},
        json={"name": "SE"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Teacher privileges required"


def test_create_course_seeds_instructor_and_returns_invite(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login_teacher(auth_client, store)
    course_id = uuid4()
    created = SimpleNamespace(
        id=course_id,
        name="SE",
        description="Fall",
        invitation_code="ABCD2345",
        created_by=teacher.id,
    )
    create_mock = AsyncMock(return_value=created)
    monkeypatch.setattr(
        "app.services.courses.generate_invite_code",
        lambda: "ABCD2345",
    )
    monkeypatch.setattr(course_crud, "create_course_with_instructor", create_mock)

    response = auth_client.post(
        "/api/v1/courses",
        headers={"Authorization": bearer},
        json={"name": "SE", "description": "Fall"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "course_id": str(course_id),
        "name": "SE",
        "description": "Fall",
        "invite_code": "ABCD2345",
        "my_role": "teacher",
        "message": "Course created",
    }
    create_mock.assert_awaited_once()
    kwargs = create_mock.await_args.kwargs
    assert kwargs["name"] == "SE"
    assert kwargs["description"] == "Fall"
    assert kwargs["created_by"] == teacher.id
    assert kwargs["invitation_code"] == "ABCD2345"
    course_route_db.commit.assert_awaited_once()


def _invite_unique_integrity_error() -> IntegrityError:
    orig = Exception("duplicate key value violates unique constraint")
    orig.constraint_name = "uq_courses_invitation_code"  # type: ignore[attr-defined]
    return IntegrityError("INSERT", {}, orig)


def test_create_course_retries_on_invite_unique_collision(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login_teacher(auth_client, store, account="teacher-retry")
    course_id = uuid4()
    created = SimpleNamespace(
        id=course_id,
        name="SE",
        description=None,
        invitation_code="SECOND01",
        created_by=teacher.id,
    )
    create_mock = AsyncMock(side_effect=[_invite_unique_integrity_error(), created])
    codes = iter(["FIRST001", "SECOND01"])
    monkeypatch.setattr(
        "app.services.courses.generate_invite_code",
        lambda: next(codes),
    )
    monkeypatch.setattr(course_crud, "create_course_with_instructor", create_mock)

    response = auth_client.post(
        "/api/v1/courses",
        headers={"Authorization": bearer},
        json={"name": "SE"},
    )
    assert response.status_code == 200
    assert response.json()["invite_code"] == "SECOND01"
    assert create_mock.await_count == 2
    course_route_db.rollback.assert_awaited()
    course_route_db.commit.assert_awaited_once()


def test_create_course_other_integrity_error_is_not_retried(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login_teacher(auth_client, store, account="teacher-other-ie")
    other = IntegrityError("INSERT", {}, Exception("fk_courses_created_by_users"))
    create_mock = AsyncMock(side_effect=other)
    monkeypatch.setattr(
        "app.services.courses.generate_invite_code",
        lambda: "ABCD2345",
    )
    monkeypatch.setattr(course_crud, "create_course_with_instructor", create_mock)

    with pytest.raises(IntegrityError):
        auth_client.post(
            "/api/v1/courses",
            headers={"Authorization": bearer},
            json={"name": "SE"},
        )
    assert create_mock.await_count == 1
    course_route_db.rollback.assert_awaited()
    course_route_db.commit.assert_not_awaited()


def test_create_course_invite_retries_exhausted_returns_503(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login_teacher(auth_client, store, account="teacher-exhaust")
    create_mock = AsyncMock(side_effect=_invite_unique_integrity_error())
    monkeypatch.setattr(
        "app.services.courses.generate_invite_code",
        lambda: "ABCD2345",
    )
    monkeypatch.setattr(course_crud, "create_course_with_instructor", create_mock)

    response = auth_client.post(
        "/api/v1/courses",
        headers={"Authorization": bearer},
        json={"name": "SE"},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Could not allocate invitation code; retry later"
    )
    assert create_mock.await_count == INVITE_COLLISION_RETRIES
    course_route_db.commit.assert_not_awaited()


def test_create_course_without_name_rejected(
    auth_client: TestClient, store: FakeStore
) -> None:
    bearer, _ = _login_teacher(auth_client, store)
    response = auth_client.post(
        "/api/v1/courses",
        headers={"Authorization": bearer},
        json={"name": "", "description": "x"},
    )
    assert response.status_code == 422


def test_delete_by_creator_succeeds(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login_teacher(auth_client, store)
    course_id = uuid4()
    course = SimpleNamespace(id=course_id, created_by=teacher.id)
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    delete_mock = AsyncMock()
    monkeypatch.setattr(course_crud, "delete_course", delete_mock)

    response = auth_client.delete(
        f"/api/v1/courses/{course_id}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 204
    assert response.content == b""
    delete_mock.assert_awaited_once_with(course_route_db, course)
    course_route_db.commit.assert_awaited_once()


def test_non_creator_cannot_delete(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login_teacher(auth_client, store)
    course_id = uuid4()
    course = SimpleNamespace(id=course_id, created_by=uuid4())
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    delete_mock = AsyncMock()
    monkeypatch.setattr(course_crud, "delete_course", delete_mock)

    response = auth_client.delete(
        f"/api/v1/courses/{course_id}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Only the course creator can delete this course"
    )
    delete_mock.assert_not_awaited()
    course_route_db.commit.assert_not_awaited()


def test_delete_missing_course_is_idempotent(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login_teacher(auth_client, store)
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=None))
    delete_mock = AsyncMock()
    monkeypatch.setattr(course_crud, "delete_course", delete_mock)

    response = auth_client.delete(
        f"/api/v1/courses/{uuid4()}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 204
    assert response.content == b""
    delete_mock.assert_not_awaited()
    course_route_db.commit.assert_not_awaited()


def test_create_requires_created_by_and_instructor_seed(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Create must pass created_by into create_course_with_instructor."""
    bearer, teacher = _login_teacher(auth_client, store, account="teacher2")
    course_id = uuid4()
    create_mock = AsyncMock(
        return_value=SimpleNamespace(
            id=course_id,
            name="N",
            description=None,
            invitation_code="ZZZZZZZZ",
            created_by=teacher.id,
        )
    )
    monkeypatch.setattr(
        "app.services.courses.generate_invite_code",
        lambda: "ZZZZZZZZ",
    )
    monkeypatch.setattr(course_crud, "create_course_with_instructor", create_mock)

    response = auth_client.post(
        "/api/v1/courses",
        headers={"Authorization": bearer},
        json={"name": "N"},
    )
    assert response.status_code == 200
    assert create_mock.await_args == call(
        course_route_db,
        name="N",
        description=None,
        created_by=teacher.id,
        invitation_code="ZZZZZZZZ",
    )


# --- shared helpers for the role-based tests below ---------------------------


def _login(
    client: TestClient,
    store: FakeStore,
    account: str,
    role: UserRole = UserRole.USER,
    name: str = "User",
) -> tuple[str, object]:
    user = seed_user(store, account_id=account, name=name, role=role)
    login = client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": "password1"},
    )
    assert login.status_code == 200
    return bearer_from(login), user


def _course(**overrides):
    base = {
        "id": uuid4(),
        "name": "SE",
        "description": "Fall",
        "invitation_code": "ABCD2345",
        "created_by": uuid4(),
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_list_courses_merges_teaching_and_studying(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, user = _login(auth_client, store, "both", UserRole.TEACHER)
    taught = _course(name="Taught", created_by=user.id)
    studied = _course(name="Studied", description=None)
    # The query returns rows already ordered by course name.
    rows_mock = AsyncMock(
        return_value=[
            (studied, "Other Teacher", 4, 30, "STUDENT", []),
            (taught, "Me", 2, 5, "TEACHER", []),
        ]
    )
    monkeypatch.setattr(course_crud, "list_my_course_rows", rows_mock)

    response = auth_client.get("/api/v1/courses", headers={"Authorization": bearer})

    assert response.status_code == 200
    rows_mock.assert_awaited_once_with(course_route_db, user.id)
    assert response.json() == [
        {
            "course_id": str(studied.id),
            "name": "Studied",
            "description": None,
            "teacher_name": "Other Teacher",
            "topic_count": 4,
            "my_role": "student",
            "my_permissions": [],
            "invite_code": "ABCD2345",
        },
        {
            "course_id": str(taught.id),
            "name": "Taught",
            "description": "Fall",
            "teacher_name": "Me",
            "topic_count": 2,
            "my_role": "teacher",
            "my_permissions": [],
            "invite_code": "ABCD2345",
            "student_count": 5,
        },
    ]


def test_list_courses_student_has_no_student_count(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "stud")
    monkeypatch.setattr(
        course_crud,
        "list_my_course_rows",
        AsyncMock(return_value=[(_course(), "T", 1, 9, "STUDENT", [])]),
    )
    body = auth_client.get("/api/v1/courses", headers={"Authorization": bearer}).json()
    assert "student_count" not in body[0]


@pytest.mark.parametrize(
    ("granted", "expected_permissions", "expected_count"),
    [
        (["view_members", "edit_topics"], ["edit_topics", "view_members"], 9),
        (["edit_topics"], ["edit_topics"], None),
        ([], [], None),
    ],
)
def test_list_courses_ta_permissions_and_student_count(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    granted: list[str],
    expected_permissions: list[str],
    expected_count: int | None,
) -> None:
    bearer, _ = _login(auth_client, store, "assist")
    assisted = _course(name="Assisted")
    studied = _course(name="Studied")
    monkeypatch.setattr(
        course_crud,
        "list_my_course_rows",
        AsyncMock(
            return_value=[
                (assisted, "T", 1, 9, "TA", granted),
                (studied, "T", 1, 7, "STUDENT", []),
            ]
        ),
    )

    body = auth_client.get("/api/v1/courses", headers={"Authorization": bearer}).json()

    ta_row, student_row = body
    assert ta_row["my_role"] == "ta"
    assert ta_row["my_permissions"] == expected_permissions
    assert ta_row.get("student_count") == expected_count
    assert student_row["my_permissions"] == []
    assert "student_count" not in student_row


def test_old_role_prefixed_paths_are_gone(
    auth_client: TestClient, store: FakeStore
) -> None:
    bearer, _ = _login(auth_client, store, "old")
    for path in ("/student/courses", "/teacher/courses"):
        response = auth_client.get(f"/api/v1{path}", headers={"Authorization": bearer})
        assert response.status_code == 404


def test_get_course_returns_role_and_teacher_name(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "stud")
    course = _course()
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    monkeypatch.setattr(
        course_crud, "get_course_role", AsyncMock(return_value="STUDENT")
    )
    monkeypatch.setattr(course_crud, "get_user_name", AsyncMock(return_value="Teacher"))

    response = auth_client.get(
        f"/api/v1/courses/{course.id}", headers={"Authorization": bearer}
    )

    assert response.status_code == 200
    assert response.json() == {
        "course_id": str(course.id),
        "name": "SE",
        "description": "Fall",
        "teacher_name": "Teacher",
        "my_role": "student",
        "my_permissions": [],
        "invite_code": "ABCD2345",
        "ai_key_configured": None,
    }


@pytest.mark.parametrize("has_key", [True, False])
def test_get_course_tells_staff_whether_the_creator_has_a_key(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    teacher_key: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    has_key: bool,
) -> None:
    bearer, _ = _login(auth_client, store, "ta1")
    course = _course()
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value="TA"))
    monkeypatch.setattr(course_crud, "get_user_name", AsyncMock(return_value="Teacher"))
    monkeypatch.setattr(course_crud, "get_ta_permissions", AsyncMock(return_value=[]))
    if not has_key:
        teacher_key.return_value = []

    response = auth_client.get(
        f"/api/v1/courses/{course.id}", headers={"Authorization": bearer}
    )

    assert response.status_code == 200
    assert response.json()["ai_key_configured"] is has_key
    assert teacher_key.await_args.args[1] == course.created_by


def test_get_course_ta_gets_own_permissions(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, user = _login(auth_client, store, "assist")
    course = _course()
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value="TA"))
    monkeypatch.setattr(course_crud, "get_user_name", AsyncMock(return_value="Teacher"))
    permissions_mock = AsyncMock(return_value=["view_members", "edit_topics"])
    monkeypatch.setattr(course_crud, "get_ta_permissions", permissions_mock)

    response = auth_client.get(
        f"/api/v1/courses/{course.id}", headers={"Authorization": bearer}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["my_role"] == "ta"
    assert body["my_permissions"] == ["edit_topics", "view_members"]
    permissions_mock.assert_awaited_once_with(
        course_route_db, course_id=course.id, user_id=user.id
    )


def test_get_course_non_member_is_404(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "outsider")
    monkeypatch.setattr(
        course_crud, "get_course_by_id", AsyncMock(return_value=_course())
    )
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value=None))
    response = auth_client.get(
        f"/api/v1/courses/{uuid4()}", headers={"Authorization": bearer}
    )
    assert response.status_code == 404


def test_update_course_by_teacher(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, user = _login(auth_client, store, "teach", UserRole.TEACHER)
    course = _course(created_by=user.id)
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    monkeypatch.setattr(
        course_crud, "is_course_instructor", AsyncMock(return_value=True)
    )

    response = auth_client.put(
        f"/api/v1/courses/{course.id}",
        headers={"Authorization": bearer},
        json={"name": "New", "description": None},
    )

    assert response.status_code == 200
    assert response.json() == {
        "course_id": str(course.id),
        "name": "New",
        "description": None,
        "invite_code": "ABCD2345",
        "message": "Course updated",
    }
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize(
    ("body", "instructor", "exists", "expected"),
    [
        ({"name": ""}, True, True, 422),
        ({"name": "x"}, False, True, 403),
        ({"name": "x"}, True, False, 404),
    ],
)
def test_update_course_errors(
    body: dict,
    instructor: bool,
    exists: bool,
    expected: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    monkeypatch.setattr(
        course_crud,
        "get_course_by_id",
        AsyncMock(return_value=_course() if exists else None),
    )
    monkeypatch.setattr(
        course_crud, "is_course_instructor", AsyncMock(return_value=instructor)
    )
    response = auth_client.put(
        f"/api/v1/courses/{uuid4()}", headers={"Authorization": bearer}, json=body
    )
    assert response.status_code == expected
    course_route_db.commit.assert_not_awaited()


def _patch_join(monkeypatch, *, role, prior=None):
    course = _course()
    monkeypatch.setattr(
        course_crud, "get_course_by_invitation_code", AsyncMock(return_value=course)
    )
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value=role))
    monkeypatch.setattr(course_crud, "get_membership", AsyncMock(return_value=prior))
    add_mock = AsyncMock()
    monkeypatch.setattr(course_crud, "add_student_membership", add_mock)
    return course, add_mock


def test_join_creates_student_membership(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, user = _login(auth_client, store, "joiner")
    course, add_mock = _patch_join(monkeypatch, role=None)

    response = auth_client.post(
        "/api/v1/courses/join",
        headers={"Authorization": bearer},
        json={"invite_code": "abcd2345"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "course_id": str(course.id),
        "name": "SE",
        "invite_code": "ABCD2345",
        "my_role": "student",
        "message": "Joined course",
    }
    add_mock.assert_awaited_once_with(
        course_route_db, course_id=course.id, user_id=user.id
    )


def test_teacher_account_cannot_join(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teacher-joiner", UserRole.TEACHER)
    _, add_mock = _patch_join(monkeypatch, role=None)
    response = auth_client.post(
        "/api/v1/courses/join",
        headers={"Authorization": bearer},
        json={"invite_code": "ABCD2345"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Student privileges required"
    add_mock.assert_not_awaited()


@pytest.mark.parametrize("role", ["TA", "STUDENT"])
def test_join_rejected_when_already_in_course(
    role: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "joiner")
    _, add_mock = _patch_join(monkeypatch, role=role)
    response = auth_client.post(
        "/api/v1/courses/join",
        headers={"Authorization": bearer},
        json={"invite_code": "ABCD2345"},
    )
    assert response.status_code == 400
    add_mock.assert_not_awaited()


def test_join_after_leaving_rejoins(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "leaver")
    prior = SimpleNamespace(left_at=datetime(2026, 11, 1, tzinfo=UTC), blocked_at=None)
    _patch_join(monkeypatch, role=None, prior=prior)
    response = auth_client.post(
        "/api/v1/courses/join",
        headers={"Authorization": bearer},
        json={"invite_code": "ABCD2345"},
    )
    assert response.status_code == 200
    assert response.json()["message"] == "Joined course"


def test_join_when_blacklisted_is_rejected(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "blocked")
    blocked_at = datetime(2026, 11, 1, tzinfo=UTC)
    prior = SimpleNamespace(left_at=blocked_at, blocked_at=blocked_at)
    _, add_mock = _patch_join(monkeypatch, role=None, prior=prior)
    response = auth_client.post(
        "/api/v1/courses/join",
        headers={"Authorization": bearer},
        json={"invite_code": "ABCD2345"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Blacklisted from this course"
    add_mock.assert_not_awaited()


def test_join_unknown_code_is_404(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "joiner")
    monkeypatch.setattr(
        course_crud, "get_course_by_invitation_code", AsyncMock(return_value=None)
    )
    response = auth_client.post(
        "/api/v1/courses/join",
        headers={"Authorization": bearer},
        json={"invite_code": "ABCD2345"},
    )
    assert response.status_code == 404


def test_student_leave_soft_deletes(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, user = _login(auth_client, store, "stud")
    course_id = uuid4()
    monkeypatch.setattr(
        course_crud, "get_course_role", AsyncMock(return_value="STUDENT")
    )
    leave_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(
        course_crud, "soft_delete_student_membership_by_ids", leave_mock
    )

    response = auth_client.delete(
        f"/api/v1/courses/{course_id}/member", headers={"Authorization": bearer}
    )

    assert response.status_code == 204
    leave_mock.assert_awaited_once_with(
        course_route_db, course_id=course_id, user_id=user.id
    )
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize("role", ["TEACHER", "TA"])
def test_teacher_or_ta_cannot_leave(
    role: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "staff", UserRole.TEACHER)
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value=role))
    leave_mock = AsyncMock()
    monkeypatch.setattr(
        course_crud, "soft_delete_student_membership_by_ids", leave_mock
    )
    response = auth_client.delete(
        f"/api/v1/courses/{uuid4()}/member", headers={"Authorization": bearer}
    )
    assert response.status_code == 403
    leave_mock.assert_not_awaited()


def test_leave_when_not_member_is_idempotent(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "stud")
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value=None))
    monkeypatch.setattr(
        course_crud,
        "soft_delete_student_membership_by_ids",
        AsyncMock(return_value=False),
    )
    response = auth_client.delete(
        f"/api/v1/courses/{uuid4()}/member", headers={"Authorization": bearer}
    )
    assert response.status_code == 204
    course_route_db.commit.assert_not_awaited()


def _member_user(account: str) -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), account_id=account, name=account.title())


def _member_row(account: str, db_role: str = "STUDENT"):
    membership = SimpleNamespace(
        role=db_role, joined_at=datetime(2026, 10, 1, tzinfo=UTC)
    )
    return _member_user(account), membership


def _patch_members(
    monkeypatch: pytest.MonkeyPatch, caller_role: str | None
) -> dict[str, SimpleNamespace]:
    """A course whose teacher ``zed`` sorts last by account, with mixed rows."""
    teacher = _member_user("zed")
    rows = [
        _member_row("alice"),
        _member_row("bob", "TA"),
        _member_row("carol"),
        _member_row("dave", "TA"),
    ]

    async def list_course_members(db, course_id, *, roles):
        return [row for row in rows if row[1].role in roles]

    async def list_ta_permissions(db, *, course_id, user_ids):
        return {user_id: ["view_members", "edit_topics"] for user_id in user_ids}

    monkeypatch.setattr(
        course_crud, "get_course_role", AsyncMock(return_value=caller_role)
    )
    monkeypatch.setattr(
        course_crud, "list_course_teachers", AsyncMock(return_value=[teacher])
    )
    monkeypatch.setattr(course_crud, "list_course_members", list_course_members)
    monkeypatch.setattr(course_crud, "list_ta_permissions", list_ta_permissions)
    return {user.account_id: user for user in (teacher, *(u for u, _ in rows))}


_CALLERS = pytest.mark.parametrize(
    ("caller_role", "own_grants"),
    [
        ("TEACHER", []),
        ("TA", ["view_members"]),
        ("TA", ["edit_topics"]),
        ("STUDENT", []),
    ],
    ids=["teacher", "ta-view-members", "ta-without-view-members", "student"],
)


@_CALLERS
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "",
            [
                ("zed", "teacher"),
                ("bob", "ta"),
                ("dave", "ta"),
                ("alice", "student"),
                ("carol", "student"),
            ],
        ),
        ("?role=teacher", [("zed", "teacher")]),
        ("?role=ta", [("bob", "ta"), ("dave", "ta")]),
        ("?role=student", [("alice", "student"), ("carol", "student")]),
    ],
)
def test_list_members_role_filter(
    query: str,
    expected: list[tuple[str, str]],
    caller_role: str,
    own_grants: list[str],
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "caller")
    _patch_members(monkeypatch, caller_role)
    monkeypatch.setattr(
        course_crud, "get_ta_permissions", AsyncMock(return_value=own_grants)
    )

    response = auth_client.get(
        f"/api/v1/courses/{uuid4()}/members{query}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 200
    assert [(row["account_id"], row["role"]) for row in response.json()] == expected


@pytest.mark.parametrize(
    ("query", "course_exists", "expected", "detail"),
    [
        ("", True, 404, "Course not found"),
        ("", False, 404, "Course not found"),
        ("?role=teacher", False, 404, "Course not found"),
        ("?role=bogus", True, 422, "Input should be 'teacher', 'ta' or 'student'"),
    ],
    ids=["non-member", "missing-course", "missing-course-filtered", "bogus-role"],
)
def test_list_members_errors(
    query: str,
    course_exists: bool,
    expected: int,
    detail: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "outsider")
    _patch_members(monkeypatch, None)
    monkeypatch.setattr(
        course_crud,
        "get_course_by_id",
        AsyncMock(return_value=_course() if course_exists else None),
    )

    response = auth_client.get(
        f"/api/v1/courses/{uuid4()}/members{query}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == expected
    body = response.json()["detail"]
    assert (body if expected == 404 else body[0]["msg"]) == detail


def test_list_members_teacher_sees_ta_permissions(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    users = _patch_members(monkeypatch, "TEACHER")

    response = auth_client.get(
        f"/api/v1/courses/{uuid4()}/members", headers={"Authorization": bearer}
    )

    assert response.status_code == 200

    def item(account: str, role: str, joined_at, permissions: list[str]) -> dict:
        user = users[account]
        return {
            "user_id": str(user.id),
            "account_id": account,
            "name": account.title(),
            "role": role,
            "joined_at": joined_at,
            "permissions": permissions,
        }

    joined = "2026-10-01T00:00:00Z"
    granted = ["edit_topics", "view_members"]
    assert response.json() == [
        item("zed", "teacher", None, []),
        item("bob", "ta", joined, granted),
        item("dave", "ta", joined, granted),
        item("alice", "student", joined, []),
        item("carol", "student", joined, []),
    ]


@_CALLERS
def test_list_members_ta_permissions_by_caller(
    caller_role: str,
    own_grants: list[str],
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "caller")
    _patch_members(monkeypatch, caller_role)
    monkeypatch.setattr(
        course_crud, "get_ta_permissions", AsyncMock(return_value=own_grants)
    )

    response = auth_client.get(
        f"/api/v1/courses/{uuid4()}/members", headers={"Authorization": bearer}
    )

    assert response.status_code == 200
    granted = ["edit_topics", "view_members"] if caller_role == "TEACHER" else []
    assert [(row["account_id"], row["permissions"]) for row in response.json()] == [
        ("zed", []),
        ("bob", granted),
        ("dave", granted),
        ("alice", []),
        ("carol", []),
    ]


def test_old_add_student_endpoint_is_removed(
    auth_client: TestClient, store: FakeStore
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    response = auth_client.post(
        f"/api/v1/courses/{uuid4()}/students",
        headers={"Authorization": bearer},
        json={"account_id": "alice"},
    )
    assert response.status_code == 404


def test_remove_student_soft_deletes(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    course = _course()
    target = uuid4()
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    monkeypatch.setattr(
        course_crud, "is_course_instructor", AsyncMock(return_value=True)
    )
    remove_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(
        course_crud, "soft_delete_student_membership_by_ids", remove_mock
    )

    response = auth_client.delete(
        f"/api/v1/courses/{course.id}/students/{target}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 204
    remove_mock.assert_awaited_once_with(
        course_route_db, course_id=course.id, user_id=target
    )
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize(
    ("instructor", "exists", "expected"),
    [(False, True, 403), (True, False, 404)],
)
def test_remove_student_errors(
    instructor: bool,
    exists: bool,
    expected: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    monkeypatch.setattr(
        course_crud,
        "get_course_by_id",
        AsyncMock(return_value=_course() if exists else None),
    )
    monkeypatch.setattr(
        course_crud, "is_course_instructor", AsyncMock(return_value=instructor)
    )
    remove_mock = AsyncMock()
    monkeypatch.setattr(
        course_crud, "soft_delete_student_membership_by_ids", remove_mock
    )
    response = auth_client.delete(
        f"/api/v1/courses/{uuid4()}/students/{uuid4()}",
        headers={"Authorization": bearer},
    )
    assert response.status_code == expected
    remove_mock.assert_not_awaited()


# --- TA assignment / permissions / revoke (#175) ---------------------------


def _patch_ta_course(
    monkeypatch: pytest.MonkeyPatch,
    *,
    instructor: bool = True,
    exists: bool = True,
    membership: object | None = None,
) -> SimpleNamespace:
    """Patch course lookups and TA write helpers; return the mocks."""
    course = _course()
    monkeypatch.setattr(
        course_crud,
        "get_course_by_id",
        AsyncMock(return_value=course if exists else None),
    )
    monkeypatch.setattr(
        course_crud, "is_course_instructor", AsyncMock(return_value=instructor)
    )
    # Assign reads the row in any state; update / revoke read the active one.
    lookup = AsyncMock(return_value=membership)
    monkeypatch.setattr(course_crud, "get_membership", lookup)
    monkeypatch.setattr(course_crud, "get_active_membership", lookup)
    mocks = SimpleNamespace(
        course=course,
        lookup=lookup,
        add=AsyncMock(),
        promote=AsyncMock(),
        set_permissions=AsyncMock(),
        remove=AsyncMock(),
    )
    monkeypatch.setattr(course_crud, "add_ta_membership", mocks.add)
    monkeypatch.setattr(course_crud, "promote_to_ta", mocks.promote)
    monkeypatch.setattr(course_crud, "set_ta_permissions", mocks.set_permissions)
    monkeypatch.setattr(course_crud, "remove_ta_from_course", mocks.remove)
    return mocks


def _membership(
    role: str,
    left_at: datetime | None = None,
    blocked_at: datetime | None = None,
    blocked_by: UUID | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        role=role, left_at=left_at, blocked_at=blocked_at, blocked_by=blocked_by
    )


_ALL_PERMISSIONS = ["edit_topics", "view_reports", "edit_summary", "view_members"]
_BLACKLISTED_MEMBERSHIP = _membership(
    "STUDENT",
    left_at=datetime(2026, 11, 1, tzinfo=UTC),
    blocked_at=datetime(2026, 11, 1, tzinfo=UTC),
    blocked_by=uuid4(),
)
_BLACKLISTED_DETAIL = "User is blacklisted; unblock before assigning as TA"


def test_assign_ta_without_permissions_grants_all(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    alice = seed_user(store, account_id="alice", name="Alice")
    membership = _membership("STUDENT")
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(alice.id),
        "account_id": "alice",
        "name": "Alice",
        "permissions": _ALL_PERMISSIONS,
        "message": "TA assigned",
    }
    mocks.lookup.assert_awaited_once_with(
        course_route_db, course_id=mocks.course.id, user_id=alice.id, for_update=True
    )
    mocks.promote.assert_awaited_once_with(
        course_route_db, membership, _ALL_PERMISSIONS
    )
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize(
    ("granted", "expected"),
    [
        (
            ["view_members", "edit_topics", "view_members"],
            ["edit_topics", "view_members"],
        ),
        ([], []),
    ],
)
def test_assign_ta_with_chosen_permissions(
    granted: list[str],
    expected: list[str],
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(store, account_id="alice", name="Alice")
    membership = _membership("STUDENT")
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice", "permissions": granted},
    )

    assert response.status_code == 200
    assert response.json()["permissions"] == expected
    mocks.promote.assert_awaited_once_with(course_route_db, membership, expected)


def test_assign_ta_adds_account_outside_the_course(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    bob = seed_user(store, account_id="bob", name="Bob")
    mocks = _patch_ta_course(monkeypatch, membership=None)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "bob"},
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == str(bob.id)
    mocks.add.assert_awaited_once_with(
        course_route_db,
        course_id=mocks.course.id,
        user_id=bob.id,
        permissions=_ALL_PERMISSIONS,
    )
    mocks.promote.assert_not_awaited()
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize("role", ["STUDENT", "TA"])
def test_assign_ta_reactivates_a_left_membership(
    role: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(store, account_id="alice", name="Alice")
    membership = _membership(role, left_at=datetime(2026, 11, 1, tzinfo=UTC))
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice"},
    )

    assert response.status_code == 200
    mocks.promote.assert_awaited_once_with(
        course_route_db, membership, _ALL_PERMISSIONS
    )
    mocks.add.assert_not_awaited()


@pytest.mark.parametrize(
    ("membership", "admin", "teacher_account", "detail"),
    [
        (_membership("TA"), False, False, "Already a TA of this course"),
        (_BLACKLISTED_MEMBERSHIP, False, False, _BLACKLISTED_DETAIL),
        (_membership("STUDENT"), True, False, "Admins cannot be TAs"),
        (None, False, True, "Teacher accounts cannot be TAs"),
    ],
)
def test_assign_ta_rejected(
    membership: object | None,
    admin: bool,
    teacher_account: bool,
    detail: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(
        store,
        account_id="alice",
        name="Alice",
        role=UserRole.TEACHER if teacher_account else UserRole.USER,
    )
    if admin:
        monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["alice"])
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    mocks.promote.assert_not_awaited()
    mocks.add.assert_not_awaited()
    course_route_db.commit.assert_not_awaited()


@pytest.mark.parametrize(
    ("membership", "constraint", "detail"),
    [
        (
            _membership("STUDENT"),
            "pk_course_ta_permissions",
            "Already a TA of this course",
        ),
        (
            None,
            "uq_course_memberships_course_id",
            "Course membership changed concurrently; retry",
        ),
    ],
)
def test_assign_ta_concurrent_write_is_400(
    membership: object | None,
    constraint: str,
    detail: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(store, account_id="alice", name="Alice")
    mocks = _patch_ta_course(monkeypatch, membership=membership)
    error = IntegrityError(
        "stmt", {}, Exception(f'duplicate key value violates "{constraint}"')
    )
    mocks.promote.side_effect = error
    mocks.add.side_effect = error

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    course_route_db.rollback.assert_awaited_once()


def test_assign_ta_unknown_account_is_404(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    mocks = _patch_ta_course(monkeypatch)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "nobody"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found"


@pytest.mark.parametrize(
    ("instructor", "exists", "expected"),
    [(False, True, 403), (True, False, 404)],
)
def test_assign_ta_requires_course_teacher(
    instructor: bool,
    exists: bool,
    expected: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(store, account_id="alice", name="Alice")
    mocks = _patch_ta_course(
        monkeypatch,
        instructor=instructor,
        exists=exists,
        membership=_membership("STUDENT"),
    )

    response = auth_client.post(
        f"/api/v1/courses/{uuid4()}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice"},
    )

    assert response.status_code == expected
    mocks.promote.assert_not_awaited()


@pytest.mark.parametrize(
    "membership",
    [
        None,
        _membership("STUDENT"),
        _membership("TA", left_at=datetime(2026, 11, 1, tzinfo=UTC)),
    ],
)
def test_assign_ta_check_returns_account_without_writing(
    membership: object | None,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    alice = seed_user(store, account_id="alice", name="Alice")
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice", "check": True},
    )

    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(alice.id),
        "account_id": "alice",
        "name": "Alice",
        "permissions": _ALL_PERMISSIONS,
        "message": "TA can be assigned",
    }
    # No row lock and no write.
    mocks.lookup.assert_awaited_once_with(
        course_route_db, course_id=mocks.course.id, user_id=alice.id
    )
    mocks.add.assert_not_awaited()
    mocks.promote.assert_not_awaited()
    course_route_db.commit.assert_not_awaited()


@pytest.mark.parametrize(
    ("membership", "admin", "teacher_account", "detail"),
    [
        (_membership("TA"), False, False, "Already a TA of this course"),
        (_BLACKLISTED_MEMBERSHIP, False, False, _BLACKLISTED_DETAIL),
        (None, True, False, "Admins cannot be TAs"),
        (None, False, True, "Teacher accounts cannot be TAs"),
    ],
)
def test_assign_ta_check_rejected(
    membership: object | None,
    admin: bool,
    teacher_account: bool,
    detail: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(
        store,
        account_id="alice",
        name="Alice",
        role=UserRole.TEACHER if teacher_account else UserRole.USER,
    )
    if admin:
        monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["alice"])
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json={"account_id": "alice", "check": True},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    course_route_db.commit.assert_not_awaited()


@pytest.mark.parametrize(
    ("account_id", "instructor", "exists", "expected"),
    [
        ("nobody", True, True, 404),
        ("alice", False, True, 403),
        ("alice", True, False, 404),
    ],
)
def test_assign_ta_check_errors(
    account_id: str,
    instructor: bool,
    exists: bool,
    expected: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    seed_user(store, account_id="alice", name="Alice")
    _patch_ta_course(monkeypatch, instructor=instructor, exists=exists)

    response = auth_client.post(
        f"/api/v1/courses/{uuid4()}/tas",
        headers={"Authorization": bearer},
        json={"account_id": account_id, "check": True},
    )

    assert response.status_code == expected
    assert "Alice" not in response.text
    course_route_db.commit.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"account_id": ""},
        {"account_id": "alice", "permissions": ["delete_course"]},
        {"account_id": "alice", "check": 1},
        {"account_id": "alice", "check": "yes"},
    ],
)
def test_assign_ta_validation_errors(
    body: dict,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    mocks = _patch_ta_course(monkeypatch, membership=_membership("STUDENT"))

    response = auth_client.post(
        f"/api/v1/courses/{mocks.course.id}/tas",
        headers={"Authorization": bearer},
        json=body,
    )

    assert response.status_code == 422
    mocks.promote.assert_not_awaited()


def test_update_ta_permissions_replaces_set(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    membership = _membership("TA")
    mocks = _patch_ta_course(monkeypatch, membership=membership)
    ta_id = uuid4()

    response = auth_client.put(
        f"/api/v1/courses/{mocks.course.id}/tas/{ta_id}",
        headers={"Authorization": bearer},
        json={"permissions": ["view_members", "view_reports"]},
    )

    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(ta_id),
        "permissions": ["view_reports", "view_members"],
        "message": "TA permissions updated",
    }
    mocks.lookup.assert_awaited_once_with(
        course_route_db, course_id=mocks.course.id, user_id=ta_id, for_update=True
    )
    mocks.set_permissions.assert_awaited_once_with(
        course_route_db, membership, ["view_reports", "view_members"]
    )
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize("membership", [None, _membership("STUDENT")])
def test_update_ta_permissions_not_a_ta_is_404(
    membership: object | None,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    response = auth_client.put(
        f"/api/v1/courses/{mocks.course.id}/tas/{uuid4()}",
        headers={"Authorization": bearer},
        json={"permissions": []},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "TA not found"
    mocks.set_permissions.assert_not_awaited()


def test_ta_cannot_update_own_permissions(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, ta = _login(auth_client, store, "assistant")
    mocks = _patch_ta_course(
        monkeypatch, instructor=False, membership=_membership("TA")
    )

    response = auth_client.put(
        f"/api/v1/courses/{mocks.course.id}/tas/{ta.id}",
        headers={"Authorization": bearer},
        json={"permissions": ["edit_topics", "view_members"]},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Course teacher required"
    mocks.set_permissions.assert_not_awaited()


@pytest.mark.parametrize("body", [{}, {"permissions": ["edit_topics", "manage_tas"]}])
def test_update_ta_permissions_validation_errors(
    body: dict,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    mocks = _patch_ta_course(monkeypatch, membership=_membership("TA"))

    response = auth_client.put(
        f"/api/v1/courses/{mocks.course.id}/tas/{uuid4()}",
        headers={"Authorization": bearer},
        json=body,
    )

    assert response.status_code == 422
    mocks.set_permissions.assert_not_awaited()


def test_revoke_ta_removes_them_from_course(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    membership = _membership("TA")
    mocks = _patch_ta_course(monkeypatch, membership=membership)

    ta_id = uuid4()

    response = auth_client.delete(
        f"/api/v1/courses/{mocks.course.id}/tas/{ta_id}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 204
    mocks.lookup.assert_awaited_once_with(
        course_route_db, course_id=mocks.course.id, user_id=ta_id, for_update=True
    )
    mocks.remove.assert_awaited_once_with(course_route_db, membership)
    course_route_db.commit.assert_awaited_once()


@pytest.mark.parametrize(
    ("instructor", "membership", "expected"),
    [
        (False, _membership("TA"), 403),
        (True, None, 404),
        (True, _membership("STUDENT"), 404),
    ],
)
def test_revoke_ta_errors(
    instructor: bool,
    membership: object | None,
    expected: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    mocks = _patch_ta_course(monkeypatch, instructor=instructor, membership=membership)

    response = auth_client.delete(
        f"/api/v1/courses/{mocks.course.id}/tas/{uuid4()}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == expected
    mocks.remove.assert_not_awaited()


@pytest.mark.parametrize(
    ("role", "permissions", "allowed"),
    [
        ("TEACHER", [], True),
        ("TA", ["view_members", "edit_topics"], True),
        ("TA", ["view_members"], False),
        ("STUDENT", [], False),
        (None, [], False),
    ],
)
def test_require_course_teacher_or_ta(
    role: str | None,
    permissions: list[str],
    allowed: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course = _course()
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=course))
    monkeypatch.setattr(course_crud, "get_course_role", AsyncMock(return_value=role))
    monkeypatch.setattr(
        course_crud, "get_ta_permissions", AsyncMock(return_value=permissions)
    )
    user = SimpleNamespace(id=uuid4())
    call_guard = courses_service.require_course_teacher_or_ta(
        AsyncMock(), user, course.id, TaPermission.EDIT_TOPICS
    )

    if allowed:
        assert asyncio.run(call_guard)[0] is course
        return
    with pytest.raises(HTTPException) as exc:
        asyncio.run(call_guard)
    assert exc.value.status_code == 403


def test_require_course_teacher_or_ta_missing_course_is_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(course_crud, "get_course_by_id", AsyncMock(return_value=None))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            courses_service.require_course_teacher_or_ta(
                AsyncMock(),
                SimpleNamespace(id=uuid4()),
                uuid4(),
                TaPermission.VIEW_MEMBERS,
            )
        )
    assert exc.value.status_code == 404


# --- Blacklist (#311) --------------------------------------------------------

_LEFT_AT = datetime(2026, 11, 1, tzinfo=UTC)
_BLOCKED_AT = datetime(2026, 11, 2, tzinfo=UTC)


def _patch_blacklist_course(
    monkeypatch: pytest.MonkeyPatch,
    *,
    instructor: bool = True,
    exists: bool = True,
    membership: object | None = None,
) -> object:
    course = _course()
    monkeypatch.setattr(
        course_crud,
        "get_course_by_id",
        AsyncMock(return_value=course if exists else None),
    )
    monkeypatch.setattr(
        course_crud, "is_course_instructor", AsyncMock(return_value=instructor)
    )
    monkeypatch.setattr(
        course_crud, "get_membership", AsyncMock(return_value=membership)
    )
    return course


def test_blacklist_active_student_removes_them(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teach", UserRole.TEACHER)
    membership = _membership("STUDENT")
    course = _patch_blacklist_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{course.id}/blacklist",
        headers={"Authorization": bearer},
        json={"user_id": str(uuid4())},
    )

    assert response.status_code == 204
    assert membership.left_at is not None
    assert membership.blocked_at is not None
    assert membership.blocked_by == teacher.id


def test_blacklist_student_who_left_keeps_left_at(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, teacher = _login(auth_client, store, "teach", UserRole.TEACHER)
    membership = _membership("STUDENT", left_at=_LEFT_AT)
    course = _patch_blacklist_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{course.id}/blacklist",
        headers={"Authorization": bearer},
        json={"user_id": str(uuid4())},
    )

    assert response.status_code == 204
    assert membership.left_at == _LEFT_AT
    assert membership.blocked_at is not None
    assert membership.blocked_by == teacher.id


def test_blacklist_again_keeps_the_original_block(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    first_teacher = uuid4()
    membership = _membership(
        "STUDENT", left_at=_LEFT_AT, blocked_at=_BLOCKED_AT, blocked_by=first_teacher
    )
    course = _patch_blacklist_course(monkeypatch, membership=membership)

    response = auth_client.post(
        f"/api/v1/courses/{course.id}/blacklist",
        headers={"Authorization": bearer},
        json={"user_id": str(uuid4())},
    )

    assert response.status_code == 204
    assert membership.blocked_at == _BLOCKED_AT
    assert membership.blocked_by == first_teacher
    assert membership.left_at == _LEFT_AT


@pytest.mark.parametrize(
    ("membership", "instructor", "exists", "expected", "detail"),
    [
        (None, True, True, 404, "Student not found"),
        (_membership("TA"), True, True, 400, "Only students can be blacklisted"),
        (
            _membership("TA", left_at=_LEFT_AT),
            True,
            True,
            400,
            "Only students can be blacklisted",
        ),
        (_membership("STUDENT"), False, True, 403, "Course teacher required"),
        (_membership("STUDENT"), True, False, 404, "Course not found"),
    ],
)
def test_blacklist_rejected(
    membership: SimpleNamespace | None,
    instructor: bool,
    exists: bool,
    expected: int,
    detail: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    before = None if membership is None else dict(vars(membership))
    course = _patch_blacklist_course(
        monkeypatch, instructor=instructor, exists=exists, membership=membership
    )

    response = auth_client.post(
        f"/api/v1/courses/{course.id}/blacklist",
        headers={"Authorization": bearer},
        json={"user_id": str(uuid4())},
    )

    assert response.status_code == expected
    assert response.json()["detail"] == detail
    if membership is not None:
        assert vars(membership) == before


@pytest.mark.parametrize("body", [{}, {"user_id": "not-a-uuid"}])
def test_blacklist_validation_errors(
    body: dict,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    response = auth_client.post(
        f"/api/v1/courses/{uuid4()}/blacklist",
        headers={"Authorization": bearer},
        json=body,
    )
    assert response.status_code == 422


@pytest.mark.parametrize("rowcount", [1, 0])
def test_unblacklist_is_204_whether_or_not_blacklisted(
    rowcount: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    course = _patch_blacklist_course(monkeypatch)
    course_route_db.execute.return_value = SimpleNamespace(rowcount=rowcount)

    response = auth_client.delete(
        f"/api/v1/courses/{course.id}/blacklist/{uuid4()}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == 204


@pytest.mark.parametrize(
    ("instructor", "exists", "expected"),
    [(False, True, 403), (True, False, 404)],
)
def test_unblacklist_requires_course_teacher(
    instructor: bool,
    exists: bool,
    expected: int,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    _patch_blacklist_course(monkeypatch, instructor=instructor, exists=exists)

    response = auth_client.delete(
        f"/api/v1/courses/{uuid4()}/blacklist/{uuid4()}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == expected


def test_list_blacklist_returns_the_rows(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    course = _course()
    member = SimpleNamespace(id=uuid4(), account_id="alice", name="Alice")
    blocked_by = uuid4()
    membership = SimpleNamespace(blocked_at=_BLOCKED_AT, blocked_by=blocked_by)
    monkeypatch.setattr(
        course_crud,
        "list_blacklisted_members",
        AsyncMock(return_value=[(course, member, membership)]),
    )

    response = auth_client.get(
        "/api/v1/courses/blacklist", headers={"Authorization": bearer}
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "course_id": str(course.id),
            "course_name": "SE",
            "user_id": str(member.id),
            "account_id": "alice",
            "name": "Alice",
            "blocked_at": "2026-11-02T00:00:00Z",
            "blocked_by": str(blocked_by),
        }
    ]


@pytest.mark.parametrize(
    ("role", "query", "expected", "detail"),
    [
        (UserRole.USER, "", 403, "Teacher privileges required"),
        (UserRole.TEACHER, "?course_id={id}", 404, "Course not found"),
    ],
)
def test_list_blacklist_rejected(
    role: UserRole,
    query: str,
    expected: int,
    detail: str,
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _ = _login(auth_client, store, "caller", role)
    course = _patch_blacklist_course(monkeypatch, instructor=False)
    monkeypatch.setattr(
        course_crud, "list_blacklisted_members", AsyncMock(return_value=[])
    )

    response = auth_client.get(
        f"/api/v1/courses/blacklist{query.format(id=course.id)}",
        headers={"Authorization": bearer},
    )

    assert response.status_code == expected
    assert response.json()["detail"] == detail


def test_list_blacklist_invalid_course_id_is_422(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
) -> None:
    bearer, _ = _login(auth_client, store, "teach", UserRole.TEACHER)
    response = auth_client.get(
        "/api/v1/courses/blacklist?course_id=not-a-uuid",
        headers={"Authorization": bearer},
    )
    assert response.status_code == 422


def test_course_description_length(
    auth_client: TestClient,
    store: FakeStore,
    course_route_db: AsyncMock,
) -> None:
    from app.schemas.course import CourseCreateRequest, CourseUpdateRequest

    description = "x" * 2000
    assert (
        CourseCreateRequest(name="SE", description=description).description
        == description
    )
    assert (
        CourseUpdateRequest(name="SE", description=description).description
        == description
    )

    bearer, _ = _login_teacher(auth_client, store)
    headers = {"Authorization": bearer}
    payload = {"name": "SE", "description": "x" * 2001}
    create_response = auth_client.post(
        "/api/v1/courses/", headers=headers, json=payload
    )
    update_response = auth_client.put(
        f"/api/v1/courses/{uuid4()}", headers=headers, json=payload
    )
    for response in (create_response, update_response):
        assert response.status_code == 422
        assert response.json()["detail"][0]["type"] == "string_too_long"
