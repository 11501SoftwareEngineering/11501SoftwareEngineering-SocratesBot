"""Persist one teacher_ai_settings row per teacher."""

import uuid

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inquiry_model import InquiryModel
from app.models.teacher_ai_settings import TeacherAiSettings


async def get_settings(
    db: AsyncSession, user_id: uuid.UUID
) -> TeacherAiSettings | None:
    return await db.get(TeacherAiSettings, user_id)


async def get_inquiry_model(db: AsyncSession, model_id: str) -> InquiryModel | None:
    """Return the catalog row for ``model_id``, or None when it is absent."""
    return await db.get(InquiryModel, model_id)


async def set_tested_model(db: AsyncSession, user_id: uuid.UUID, model_id: str) -> None:
    """Record the model that last passed the teacher's test. The caller commits."""
    await db.execute(
        insert(TeacherAiSettings)
        .values(user_id=user_id, tested_model_id=model_id)
        .on_conflict_do_update(
            index_elements=[TeacherAiSettings.user_id],
            set_={"tested_model_id": model_id},
        )
    )


async def set_default_model(
    db: AsyncSession, user_id: uuid.UUID, model_id: str
) -> bool:
    """Make the tested model the default. False if ``model_id`` is not that model.

    One statement, so a test finishing in another tab cannot slip in between.
    The caller commits.
    """
    saved = await db.scalar(
        update(TeacherAiSettings)
        .where(
            TeacherAiSettings.user_id == user_id,
            TeacherAiSettings.tested_model_id == model_id,
        )
        .values(default_model_id=model_id)
        .returning(TeacherAiSettings.user_id)
    )
    return saved is not None
