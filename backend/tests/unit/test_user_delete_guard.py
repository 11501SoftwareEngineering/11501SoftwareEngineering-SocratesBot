"""Unit tests for the admin guard in ``crud.user.delete_user`` (no database)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.enums import UserRole
from app.core.yaml_config import yaml_config
from app.crud import user as user_crud


@pytest.mark.parametrize("role", [UserRole.USER, UserRole.TEACHER])
def test_delete_user_rejects_config_elevated_admin(
    monkeypatch: pytest.MonkeyPatch, role: UserRole
) -> None:
    monkeypatch.setattr(yaml_config, "SUPER_ADMIN_ACCOUNTS", ["boss"])
    db = AsyncMock()

    with pytest.raises(ValueError, match="elevated admin"):
        asyncio.run(
            user_crud.delete_user(
                db, SimpleNamespace(account_id="boss", role=role.value)
            )
        )

    db.execute.assert_not_awaited()
    db.delete.assert_not_awaited()
    db.commit.assert_not_awaited()
