"""Shared fake-store fixtures for auth and admin API tests."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authz import is_reserved_super_admin_account
from app.core.database import get_db
from app.core.enums import UserRole
from app.core.redis import get_redis
from app.core.security import hash_password
from app.crud.auth import RenewOutcome, RenewResult
from app.main import app


@dataclass
class FakePassword:
    password_hash: str
    must_change_password: bool = False


@dataclass
class FakeLanguage:
    code: str


@dataclass
class FakeUserLanguage:
    language: FakeLanguage


@dataclass
class FakeUser:
    id: uuid.UUID
    account_id: str
    name: str
    role: str
    password: FakePassword
    languages: list[FakeUserLanguage] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class FakeStore:
    def __init__(self) -> None:
        self.users_by_account: dict[str, FakeUser] = {}
        self.users_by_id: dict[uuid.UUID, FakeUser] = {}
        self.refresh_by_raw: dict[str, uuid.UUID] = {}
        # Refresh row id (``sid`` of access tokens) -> user id.
        self.sessions: dict[uuid.UUID, uuid.UUID] = {}

    def start_session(self, user_id: uuid.UUID) -> uuid.UUID:
        session_id = uuid.uuid4()
        self.sessions[session_id] = user_id
        return session_id

    def end_sessions(self, user_id: uuid.UUID) -> None:
        self.refresh_by_raw = {
            k: v for k, v in self.refresh_by_raw.items() if v != user_id
        }
        self.sessions = {k: v for k, v in self.sessions.items() if v != user_id}


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def auth_client(client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch):
    async def fake_get_user_by_account(_db, account_id: str):
        return store.users_by_account.get(account_id)

    async def fake_get_user_by_id(_db, user_id: uuid.UUID):
        return store.users_by_id.get(user_id)

    async def fake_create_user(
        _db,
        *,
        account_id: str,
        name: str,
        password: str,
        role: UserRole = UserRole.USER,
        must_change_password: bool = False,
    ):
        if account_id in store.users_by_account:
            # Same as the unique constraint on users.account_id.
            raise IntegrityError("INSERT INTO users", {}, Exception("duplicate key"))
        user = FakeUser(
            id=uuid.uuid4(),
            account_id=account_id,
            name=name,
            role=role.value,
            password=FakePassword(
                password_hash=hash_password(password),
                must_change_password=must_change_password,
            ),
            languages=[FakeUserLanguage(language=FakeLanguage(code="zh-TW"))],
        )
        store.users_by_account[account_id] = user
        store.users_by_id[user.id] = user
        return user

    def fake_preferred_language_code(user: FakeUser) -> str:
        if user.languages:
            return user.languages[0].language.code
        return "zh-TW"

    async def fake_create_refresh(_db, user_id: uuid.UUID) -> tuple[uuid.UUID, str]:
        raw = f"refresh-{user_id}"
        store.refresh_by_raw[raw] = user_id
        return store.start_session(user_id), raw

    async def fake_get_user_id(_db, raw_refresh: str):
        return store.refresh_by_raw.get(raw_refresh)

    async def fake_get_active_user_id(_db, raw_refresh: str):
        return store.refresh_by_raw.get(raw_refresh)

    async def fake_session_exists(
        _db, session_id: uuid.UUID, user_id: uuid.UUID
    ) -> bool:
        return store.sessions.get(session_id) == user_id

    async def fake_lock_user(_db, user_id: uuid.UUID) -> None:
        return None

    async def fake_get_password_hash(_db, user_id: uuid.UUID) -> str | None:
        return store.users_by_id[user_id].password.password_hash

    async def fake_revoke_all(_db, user_id: uuid.UUID) -> None:
        store.end_sessions(user_id)

    async def fake_renew(
        raw_refresh: str, *, expected_user_id: uuid.UUID | None = None
    ) -> RenewResult:
        user_id = store.refresh_by_raw.get(raw_refresh)
        if user_id is None or expected_user_id not in (None, user_id):
            return RenewResult(outcome=RenewOutcome.REJECTED)
        new_raw = f"refresh-{user_id}-rotated"
        store.refresh_by_raw.pop(raw_refresh, None)
        store.refresh_by_raw[new_raw] = user_id
        return RenewResult(
            outcome=RenewOutcome.ROTATED,
            user_id=user_id,
            session_id=store.start_session(user_id),
            raw_refresh=new_raw,
            raw_csrf="csrf-rotated",
        )

    async def fake_update_password(
        _db,
        current_user: FakeUser,
        *,
        new_password: str,
        must_change_password: bool = False,
    ) -> None:
        current_user.password.password_hash = hash_password(new_password)
        current_user.password.must_change_password = must_change_password

    async def fake_update_preferred_language(
        _db,
        current_user: FakeUser,
        *,
        code: str,
    ):
        current_user.languages = [FakeUserLanguage(language=FakeLanguage(code=code))]
        return current_user

    async def fake_delete_user(_db, current_user: FakeUser) -> None:
        if is_reserved_super_admin_account(current_user.account_id):
            raise ValueError("elevated admin accounts may not be deleted")
        store.users_by_account.pop(current_user.account_id, None)
        store.users_by_id.pop(current_user.id, None)
        store.end_sessions(current_user.id)

    monkeypatch.setattr("app.crud.user.get_user_by_account", fake_get_user_by_account)
    monkeypatch.setattr("app.crud.user.get_user_by_id", fake_get_user_by_id)
    monkeypatch.setattr("app.crud.user.create_user", fake_create_user)
    monkeypatch.setattr("app.crud.user.update_password", fake_update_password)
    monkeypatch.setattr(
        "app.crud.user.update_preferred_language", fake_update_preferred_language
    )
    monkeypatch.setattr("app.crud.user.delete_user", fake_delete_user)
    monkeypatch.setattr(
        "app.crud.user.preferred_language_code", fake_preferred_language_code
    )
    monkeypatch.setattr("app.crud.auth.create_refresh_token", fake_create_refresh)
    monkeypatch.setattr("app.crud.auth.get_user_id_for_refresh", fake_get_user_id)
    monkeypatch.setattr(
        "app.crud.auth.get_active_user_id_for_refresh", fake_get_active_user_id
    )
    monkeypatch.setattr("app.crud.auth.revoke_all_for_user", fake_revoke_all)
    monkeypatch.setattr("app.crud.auth.renew_with_lock", fake_renew)
    monkeypatch.setattr("app.crud.auth.session_exists", fake_session_exists)
    monkeypatch.setattr("app.crud.auth.lock_user", fake_lock_user)
    monkeypatch.setattr("app.crud.user.get_password_hash", fake_get_password_hash)

    class _Db:
        """Fake session; crud calls are patched, so commit/rollback do nothing."""

        async def commit(self) -> None:
            return None

        async def rollback(self) -> None:
            return None

    class _Redis:
        """Minimal async Redis stand-in for login rate-limit counters."""

        def __init__(self) -> None:
            self._values: dict[str, int] = {}
            self._ttls: dict[str, int] = {}

        async def ping(self) -> bool:
            return True

        async def get(self, name: str) -> str | None:
            if name not in self._values:
                return None
            return str(self._values[name])

        async def incr(self, name: str) -> int:
            self._values[name] = self._values.get(name, 0) + 1
            return self._values[name]

        async def decr(self, name: str) -> int:
            self._values[name] = self._values.get(name, 0) - 1
            return self._values[name]

        async def expire(self, name: str, time: int) -> bool:
            if name in self._values:
                self._ttls[name] = time
                return True
            return False

        async def delete(self, *names: str) -> int:
            removed = 0
            for name in names:
                if name in self._values:
                    del self._values[name]
                    removed += 1
                self._ttls.pop(name, None)
            return removed

        async def ttl(self, name: str) -> int:
            if name not in self._values:
                return -2
            return self._ttls.get(name, -1)

    async def provide_db():
        return _Db()

    redis = _Redis()

    async def provide_redis():
        return redis

    app.dependency_overrides[get_db] = provide_db
    app.dependency_overrides[get_redis] = provide_redis
    yield client
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_redis, None)


def seed_user(
    store: FakeStore,
    *,
    account_id: str,
    password: str = "password1",
    name: str = "User",
    role: UserRole = UserRole.USER,
    must_change_password: bool = False,
) -> FakeUser:
    """Insert a user into the fake store (bypasses public register)."""
    user = FakeUser(
        id=uuid.uuid4(),
        account_id=account_id,
        name=name,
        role=role.value,
        password=FakePassword(
            password_hash=hash_password(password),
            must_change_password=must_change_password,
        ),
        languages=[FakeUserLanguage(language=FakeLanguage(code="zh-TW"))],
    )
    store.users_by_account[account_id] = user
    store.users_by_id[user.id] = user
    return user


def bearer_from(response) -> str:
    value = response.headers.get("authorization")
    assert value is not None
    assert value.lower().startswith("bearer ")
    return value


@pytest.fixture
def course_route_db(auth_client: TestClient) -> AsyncMock:
    """Override get_db with an AsyncMock session for course route tests."""
    db = AsyncMock(spec=AsyncSession)

    async def provide_db() -> AsyncMock:
        return db

    auth_client.app.dependency_overrides[get_db] = provide_db
    return db


@pytest.fixture
def teacher_key(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The course teacher has one saved key. Set ``return_value = []`` for none."""
    list_keys = AsyncMock(return_value=[SimpleNamespace(ciphertext="stored")])
    monkeypatch.setattr("app.crud.teacher_api_keys.list_keys", list_keys)
    monkeypatch.setattr(
        "app.services.teacher_ai_settings.decrypt_api_key", lambda _: "sk-or-teacher"
    )
    return list_keys


def stage1_output(fields: dict, **design: object) -> dict:
    """Wrap eight flat setup fields in the Stage 1 output the model returns."""
    brief = {
        "learnerBand": fields["age_band"],
        "targetExchanges": fields["max_turns"],
        "theme": fields["topic"],
        "inquiryQuestion": fields["core_question"],
        "inquiryFocus": fields["inquiry_focus"],
        "necessaryContext": fields["background_info"],
        "exclusions": fields["exclusions"],
        "openingMessage": fields["opening_message"],
    }
    return {
        "inputCheck": {"status": "usable", "message": ""},
        "design": {
            "brief": brief,
            "assessments": [],
            "clarificationQuestions": [],
            "suggestions": [],
            "warnings": [],
            **design,
        },
    }
