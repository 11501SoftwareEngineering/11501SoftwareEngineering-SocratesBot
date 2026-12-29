"""Persist one teacher_ai_settings row per teacher."""

import uuid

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


async def set_default_model(
    db: AsyncSession, user_id: uuid.UUID, model_id: str
) -> None:
    """Set the default model. A second call replaces the previous id."""
    stmt = (
        insert(TeacherAiSettings)
        .values(user_id=user_id, default_model_id=model_id)
        .on_conflict_do_update(
            index_elements=[TeacherAiSettings.user_id],
            set_={"default_model_id": model_id},
        )
    )
    await db.execute(stmt)
    await db.commit()
