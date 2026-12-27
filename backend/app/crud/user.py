from __future__ import annotations

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.core.authz import is_reserved_super_admin_account
from app.core.config import settings
from app.core.enums import UserRole
from app.core.locales import SUPPORTED_LOCALES
from app.core.security import hash_password
from app.models.course import Course, CourseMembership
from app.models.session import Session
from app.models.topic import Topic
from app.models.user import Language, User, UserLanguage, UserPassword


async def get_language_by_code(db: AsyncSession, code: str) -> Language | None:
    """Look up a language row by its BCP-47-style code.

    Args:
        db: Async SQLAlchemy session.
        code: Language code (for example ``zh-TW``).

    Returns:
        Matching ``Language`` row, or ``None`` if not found.
    """
    result = await db.execute(select(Language).where(Language.code == code))
    return result.scalar_one_or_none()


async def ensure_language(db: AsyncSession, code: str) -> Language:
    """Return a supported language row, creating it if missing.

    Args:
        db: Async SQLAlchemy session.
        code: Canonical supported locale code (``zh-TW`` / ``en`` / ``es``).

    Returns:
        Matching ``Language`` row (existing or newly created).

    Raises:
        ValueError: If ``code`` is not in the supported locale registry.
    """
    if code not in SUPPORTED_LOCALES:
        raise ValueError(f"unsupported language code: {code}")
    language = await get_language_by_code(db, code)
    if language is not None:
        return language
    locale = SUPPORTED_LOCALES[code]
    language = Language(code=locale.code, name=locale.name)
    try:
        async with db.begin_nested():
            db.add(language)
            await db.flush()
    except IntegrityError:
        language = await get_language_by_code(db, code)
        if language is None:
            raise
        return language
    return language


async def ensure_default_language(db: AsyncSession) -> Language:
    """Return the configured default language, creating it if missing.

    Args:
        db: Async SQLAlchemy session.

    Returns:
        ``Language`` for ``settings.DEFAULT_LANGUAGE_CODE`` (existing or new).
    """
    return await ensure_language(db, settings.DEFAULT_LANGUAGE_CODE)


async def get_user_by_account(db: AsyncSession, account_id: str) -> User | None:
    """Load a user by account_id with password and languages eagerly loaded.

    Args:
        db: Async SQLAlchemy session.
        account_id: Unique login account identifier.

    Returns:
        Matching ``User``, or ``None`` if not found.
    """
    result = await db.execute(
        select(User)
        .where(User.account_id == account_id)
        .options(
            selectinload(User.password),
            selectinload(User.languages).selectinload(UserLanguage.language),
        )
    )
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Load a user by id with password and languages eagerly loaded.

    Args:
        db: Async SQLAlchemy session.
        user_id: Primary key of the user.

    Returns:
        Matching ``User``, or ``None`` if not found.
    """
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.password),
            selectinload(User.languages).selectinload(UserLanguage.language),
        )
    )
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    *,
    account_id: str,
    name: str,
    password: str,
    role: UserRole = UserRole.USER,
    must_change_password: bool = False,
) -> User:
    """Persist a new user with hashed password and default language preference.

    Args:
        db: Async SQLAlchemy session.
        account_id: Unique login account identifier.
        name: Display name.
        password: Plaintext password (hashed before storage).
        role: System role to assign (default ``USER``).
        must_change_password: When ``True``, non-exempt routes return 403.

    Returns:
        Reloaded ``User`` with password and languages loaded.

    Raises:
        RuntimeError: If the user cannot be reloaded after commit.
    """
    language = await ensure_default_language(db)
    password_digest = await run_in_threadpool(hash_password, password)
    user = User(account_id=account_id, name=name, role=role.value)
    user.password = UserPassword(
        password_hash=password_digest,
        must_change_password=must_change_password,
    )
    user.languages = [UserLanguage(language=language)]
    db.add(user)
    await db.commit()
    loaded = await get_user_by_id(db, user.id)
    if loaded is None:
        raise RuntimeError("failed to reload created user")
    return loaded


def preferred_language_code(user: User) -> str:
    """Return the user's first language code, or the configured default.

    Args:
        user: User with ``languages`` (and nested ``language``) available.

    Returns:
        Preferred language code string (for example ``zh-TW``).
    """
    if user.languages:
        return user.languages[0].language.code
    return settings.DEFAULT_LANGUAGE_CODE


async def update_preferred_language(
    db: AsyncSession,
    user: User,
    *,
    code: str,
) -> User:
    """Replace the user's languages with a single preferred language row.

    Args:
        db: Async SQLAlchemy session.
        user: User whose preference is being updated.
        code: Canonical supported locale code.

    Returns:
        Reloaded ``User`` with languages loaded.

    Raises:
        RuntimeError: If the user cannot be reloaded after commit.
        ValueError: If ``code`` is not supported.
    """
    language = await ensure_language(db, code)
    # Serialize concurrent PATCHes: lock the user row, then replace language
    # rows with an explicit DELETE so a stale identity-map cannot leave extras.
    locked = (
        await db.execute(select(User).where(User.id == user.id).with_for_update())
    ).scalar_one()
    await db.execute(delete(UserLanguage).where(UserLanguage.user_id == locked.id))
    locked.languages = [UserLanguage(language=language)]
    await db.commit()
    loaded = await get_user_by_id(db, user.id)
    if loaded is None:
        raise RuntimeError("failed to reload user after preference update")
    return loaded


async def get_password_hash(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    """Read the stored hash from the database, not from a loaded ``User``."""
    return await db.scalar(
        select(UserPassword.password_hash).where(UserPassword.user_id == user_id)
    )


async def update_password(
    db: AsyncSession,
    user: User,
    *,
    new_password: str,
    must_change_password: bool = False,
) -> None:
    """Replace the password hash and the must-change flag. The caller commits.

    Args:
        db: Async SQLAlchemy session.
        user: User with ``password`` relation loaded.
        new_password: Plaintext password (hashed before storage).
        must_change_password: Value to store after the update.

    Raises:
        RuntimeError: If the user has no password row.
    """
    if user.password is None:
        raise RuntimeError("user has no password row")
    user.password.password_hash = await run_in_threadpool(hash_password, new_password)
    user.password.must_change_password = must_change_password
    await db.flush()


async def delete_user(db: AsyncSession, target: User) -> None:
    """Delete a student (``USER``) or ``TEACHER`` and everything they own.

    - Their sessions (messages, reports cascade) and course memberships (TA
      permissions cascade) are deleted here; those foreign keys have no
      ``ON DELETE CASCADE``.
    - Topics they created in someone else's course (as a TA or co-instructor)
      are handed to that course's creator so the topics survive.
    - Password, language and refresh rows, AI settings and the courses they
      created are removed by Postgres ``ON DELETE CASCADE``.

    Args:
        db: Async SQLAlchemy session.
        target: User row to delete (the DB role is always ``USER`` or
            ``TEACHER``).

    Raises:
        ValueError: If ``target`` is a config-elevated admin
            (``SUPER_ADMIN_ACCOUNTS``).
    """
    if is_reserved_super_admin_account(target.account_id):
        raise ValueError("elevated admin accounts may not be deleted")
    await db.execute(delete(Session).where(Session.user_id == target.id))
    await db.execute(
        delete(CourseMembership).where(CourseMembership.user_id == target.id)
    )
    course_creator = (
        select(Course.created_by).where(Course.id == Topic.course_id).scalar_subquery()
    )
    await db.execute(
        update(Topic)
        .where(Topic.created_by == target.id)
        .values(created_by=course_creator)
    )
    await db.delete(target)
    await db.commit()
