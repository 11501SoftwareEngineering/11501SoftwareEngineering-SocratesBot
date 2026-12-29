"""Unit tests for the admin console service (no database)."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.core.enums import UserRole
from app.crud import admin_console as admin_crud
from app.schemas.admin_console import AdminAccountFilter, AdminUserRenameRequest
from app.services import admin_console as service
from app.services import key_pool


def _patch_target(monkeypatch: pytest.MonkeyPatch, target) -> dict[str, AsyncMock]:
    mocks = {
        "get": AsyncMock(return_value=target),
        "update": AsyncMock(),
        "revoke": AsyncMock(),
    }
    monkeypatch.setattr("app.services.admin_console.user.get_user_by_id", mocks["get"])
    monkeypatch.setattr(
        "app.services.admin_console.user.update_password", mocks["update"]
    )
    monkeypatch.setattr(
        "app.services.admin_console.auth.revoke_all_for_user", mocks["revoke"]
    )
    monkeypatch.setattr(
        "app.services.admin_console.generate_initial_password", lambda: "new-pass"
    )
    monkeypatch.setattr("app.services.admin_console.is_super_admin", lambda _u: False)
    return mocks


@pytest.mark.parametrize("role", [UserRole.USER, UserRole.TEACHER])
def test_reset_password_sets_flag_and_revokes_sessions(
    monkeypatch: pytest.MonkeyPatch, role: UserRole
) -> None:
    target = SimpleNamespace(id=uuid.uuid4(), account_id="u1", role=role.value)
    mocks = _patch_target(monkeypatch, target)
    db = AsyncMock()

    result = asyncio.run(service.reset_user_password(db, target.id))

    assert result.password == "new-pass"
    mocks["update"].assert_awaited_once_with(
        db, target, new_password="new-pass", must_change_password=True
    )
    mocks["revoke"].assert_awaited_once_with(db, target.id)
    db.commit.assert_awaited_once()


def test_reset_password_missing_user_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    mocks = _patch_target(monkeypatch, None)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.reset_user_password(AsyncMock(), uuid.uuid4()))
    assert exc.value.status_code == 404
    mocks["update"].assert_not_awaited()


def test_list_users_trims_keyword_and_computes_offset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counts = {"USER": 0, "TEACHER": 0, "ADMIN": 0}
    list_users = AsyncMock(return_value=([], 0, counts))
    monkeypatch.setattr("app.services.admin_console.admin_crud.list_users", list_users)
    monkeypatch.setattr(
        "app.services.admin_console.yaml_config.SUPER_ADMIN_ACCOUNTS", ["root"]
    )

    page = asyncio.run(
        service.list_users(
            AsyncMock(),
            category=AdminAccountFilter.ADMIN,
            q="  abc ",
            page=3,
            page_size=20,
        )
    )

    assert page.total == 0
    assert page.page == 3
    assert page.counts.ADMIN == 0
    kwargs = list_users.await_args.kwargs
    assert kwargs == {
        "category": "ADMIN",
        "super_admin_accounts": ["root"],
        "q": "abc",
        "offset": 40,
        "limit": 20,
    }


def _row(account_id: str, role: UserRole) -> admin_crud.UserRow:
    return admin_crud.UserRow(
        id=uuid.uuid4(),
        account_id=account_id,
        name="Old",
        role=role.value,
        must_change_password=False,
        course_count=0,
        created_at=datetime.now(UTC),
    )


def test_rename_user_updates_name(monkeypatch: pytest.MonkeyPatch) -> None:
    row = _row("teach1", UserRole.TEACHER)
    stored = replace(row, name="New", course_count=3)
    update = AsyncMock(return_value=stored)
    monkeypatch.setattr(
        "app.services.admin_console.admin_crud.get_user", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(
        "app.services.admin_console.admin_crud.update_user_name", update
    )
    db = AsyncMock()

    result = asyncio.run(
        service.rename_user(db, row.id, AdminUserRenameRequest(name=" New "))
    )

    # The response is the row read back after the update, not the earlier one.
    assert (result.name, result.course_count) == ("New", 3)
    update.assert_awaited_once_with(db, row.id, "New")


def test_rename_user_deleted_before_update_is_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _row("teach1", UserRole.TEACHER)
    monkeypatch.setattr(
        "app.services.admin_console.admin_crud.get_user", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(
        "app.services.admin_console.admin_crud.update_user_name",
        AsyncMock(return_value=None),
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            service.rename_user(AsyncMock(), row.id, AdminUserRenameRequest(name="X"))
        )
    assert exc.value.status_code == 404


def test_rename_super_admin_is_403(monkeypatch: pytest.MonkeyPatch) -> None:
    row = _row("root", UserRole.USER)
    update = AsyncMock()
    monkeypatch.setattr(
        "app.services.admin_console.admin_crud.get_user", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(
        "app.services.admin_console.admin_crud.update_user_name", update
    )
    monkeypatch.setattr(
        "app.services.admin_console.is_reserved_super_admin_account",
        lambda account: account == "root",
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            service.rename_user(AsyncMock(), row.id, AdminUserRenameRequest(name="X"))
        )
    assert exc.value.status_code == 403
    update.assert_not_awaited()


def test_day_range_open_ended_at_date_max() -> None:
    # The day after 9999-12-31 does not exist: no upper bound instead of a 500.
    lower, upper = service._day_range(date(2026, 12, 1), date.max)
    assert lower is not None
    assert upper is None


def test_deleting_a_teacher_drops_their_keys_from_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = SimpleNamespace(
        id=uuid.uuid4(), account_id="t1", role=UserRole.TEACHER.value
    )
    _patch_target(monkeypatch, target)
    monkeypatch.setattr("app.services.admin_console.user.delete_user", AsyncMock())
    key_pool.teacher_key_pool(target.id, ("one", "two"))

    asyncio.run(service.delete_user(AsyncMock(), target.id))

    assert target.id not in key_pool._teacher_pools
