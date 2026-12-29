"""Persist a teacher's OpenRouter keys. Callers own the transaction."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.teacher_api_key import TeacherApiKey
from app.models.user import User


async def lock_owner(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Serialize changes to one teacher's key list (e.g. from two tabs)."""
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())


async def list_keys(db: AsyncSession, user_id: uuid.UUID) -> list[TeacherApiKey]:
    """The teacher's keys, first choice first."""
    return list(
        await db.scalars(
            select(TeacherApiKey)
            .where(TeacherApiKey.user_id == user_id)
            .order_by(TeacherApiKey.position, TeacherApiKey.id)
        )
    )


async def add_key(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    ciphertext: str,
    masked_key: str,
    position: int,
) -> TeacherApiKey:
    row = TeacherApiKey(
        user_id=user_id,
        ciphertext=ciphertext,
        masked_key=masked_key,
        position=position,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row


async def delete_key(db: AsyncSession, user_id: uuid.UUID, key_id: uuid.UUID) -> None:
    await db.execute(
        delete(TeacherApiKey).where(
            TeacherApiKey.id == key_id, TeacherApiKey.user_id == user_id
        )
    )


async def set_order(db: AsyncSession, ordered: Sequence[TeacherApiKey]) -> None:
    for position, row in enumerate(ordered):
        row.position = position
    await db.flush()
