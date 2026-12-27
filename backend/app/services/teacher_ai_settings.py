"""Read and update a teacher's provider key and default model."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_api_key, encrypt_api_key
from app.crud import course as course_crud
from app.crud import teacher_ai_settings as settings_crud
from app.models.inquiry_model import InquiryModel
from app.models.teacher_ai_settings import TeacherAiSettings
from app.models.user import User
from app.schemas.teacher_ai_settings import (
    AiSettingsResponse,
    ApiKeyRequest,
    ApiKeyResponse,
    DefaultModelRequest,
    DefaultModelResponse,
    DefaultModelUpdateResponse,
)
from app.services.ai_usage import AttributedKey

_MIN_MASKED = 20


def mask_api_key(api_key: str) -> str:
    """Return the first 3 characters, three dots, and the last 4."""
    if len(api_key) < _MIN_MASKED:
        return "..."
    return f"{api_key[:3]}...{api_key[-4:]}"


def _default_model(model: InquiryModel | None) -> DefaultModelResponse | None:
    if model is None:
        return None
    return DefaultModelResponse(id=model.model_id, name=model.name)


async def _loaded_default(
    db: AsyncSession, row: TeacherAiSettings | None
) -> DefaultModelResponse | None:
    model_id = (
        settings.OPENAI_MODEL
        if row is None or row.default_model_id is None
        else row.default_model_id
    )
    model = await settings_crud.get_inquiry_model(db, model_id)
    return _default_model(model)


async def read_settings(db: AsyncSession, current_user: User) -> AiSettingsResponse:
    row = await settings_crud.get_settings(db, current_user.id)
    stored = row is not None and row.api_key_ciphertext is not None
    return AiSettingsResponse(
        configured=stored,
        masked_key=row.masked_key if stored and row is not None else None,
        updated_at=None if row is None else row.key_updated_at,
        default_model=await _loaded_default(db, row),
    )


async def save_api_key(
    db: AsyncSession, current_user: User, payload: ApiKeyRequest
) -> ApiKeyResponse:
    row = await settings_crud.save_api_key(
        db,
        current_user.id,
        encrypt_api_key(payload.api_key),
        mask_api_key(payload.api_key),
    )
    if (
        row.api_key_ciphertext is None
        or row.masked_key is None
        or row.key_updated_at is None
    ):
        raise RuntimeError("failed to store teacher ai settings")
    return ApiKeyResponse(
        configured=True,
        masked_key=row.masked_key,
        updated_at=row.key_updated_at,
    )


async def openrouter_api_key(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    course_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
) -> str:
    """Return the teacher key or server-attributed credential (pool resolves at dispatch).

    ``course_id`` and ``topic_id`` are recorded with each call so the admin
    console can show its activity.
    """
    row = await settings_crud.get_settings(db, user_id)
    stored = None if row is None else row.api_key_ciphertext
    if not isinstance(stored, str) or stored == "":
        return AttributedKey(
            settings.OPENAI_API_KEY.get_secret_value(),
            user_id,
            "server",
            course_id,
            topic_id=topic_id,
        )
    try:
        return AttributedKey(
            decrypt_api_key(stored),
            user_id,
            "teacher",
            course_id,
            topic_id=topic_id,
        )
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Teacher API key cannot be read",
        ) from None


async def clear_api_key(db: AsyncSession, current_user: User) -> None:
    await settings_crud.clear_api_key(db, current_user.id)


async def set_default_model(
    db: AsyncSession, current_user: User, payload: DefaultModelRequest
) -> DefaultModelUpdateResponse:
    model = await settings_crud.get_inquiry_model(db, payload.model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unknown model",
        )
    await settings_crud.set_default_model(db, current_user.id, model.model_id)
    return DefaultModelUpdateResponse(
        default_model=DefaultModelResponse(id=model.model_id, name=model.name),
        message="Default model updated",
    )


async def effective_default_model(db: AsyncSession, teacher_id: uuid.UUID) -> str:
    """Use the course owner's saved catalog model, otherwise the server default.

    A stale saved selection fails explicitly instead of silently changing models.
    Server fallback remains valid without a catalog row for legacy deployments.
    """
    row = await settings_crud.get_settings(db, teacher_id)
    selected = None if row is None else row.default_model_id
    if selected is None:
        return settings.OPENAI_MODEL
    if await settings_crud.get_inquiry_model(db, selected) is None:
        raise HTTPException(
            status_code=422, detail="Saved default model is unavailable"
        )
    return selected


async def course_api_key(
    db: AsyncSession,
    course_id: uuid.UUID,
    *,
    topic_id: uuid.UUID | None = None,
) -> str:
    """Resolve the course owner's key, never the caller's billing identity.

    ``topic_id`` links the calls to their activity in the admin console.
    """
    course = await course_crud.get_course_by_id(db, course_id)
    if course is None:
        raise HTTPException(status_code=503, detail="AI course is unavailable")
    return await openrouter_api_key(
        db,
        course.created_by,
        course_id=course_id,
        topic_id=topic_id,
    )


# Shown only to the user whose own key ran out of credit. Everyone else gets the
# generic unavailable copy, because server credit is an operator concern.
CREDITS_EXHAUSTED_DETAIL = "AI credits insufficient"


def uses_own_key(api_key: str, user_id: uuid.UUID) -> bool:
    """True when this call is billed to ``user_id``'s own key."""
    return (
        isinstance(api_key, AttributedKey)
        and api_key.source == "teacher"
        and api_key.teacher_id == user_id
    )
