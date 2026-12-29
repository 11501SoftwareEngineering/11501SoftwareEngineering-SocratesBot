"""Read and update a teacher's provider keys and default model."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_api_key, encrypt_api_key
from app.crud import course as course_crud
from app.crud import teacher_ai_settings as settings_crud
from app.crud import teacher_api_keys as keys_crud
from app.models.inquiry_model import InquiryModel
from app.models.teacher_ai_settings import TeacherAiSettings
from app.models.teacher_api_key import TeacherApiKey
from app.models.user import User
from app.schemas.teacher_ai_settings import (
    AiSettingsResponse,
    ApiKeyOrderRequest,
    ApiKeyRequest,
    ApiKeyResponse,
    ApiKeysResponse,
    DefaultModelRequest,
    DefaultModelResponse,
    DefaultModelUpdateResponse,
)
from app.services.ai_usage import AttributedKey
from app.services.key_pool import forget_teacher_pool

_MIN_MASKED = 20
MAX_API_KEYS = 10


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
        settings.OPENROUTER_DEFAULT_MODEL
        if row is None or row.default_model_id is None
        else row.default_model_id
    )
    model = await settings_crud.get_inquiry_model(db, model_id)
    return _default_model(model)


def _key_list(rows: list[TeacherApiKey]) -> ApiKeysResponse:
    return ApiKeysResponse(
        configured=bool(rows),
        api_keys=[ApiKeyResponse.model_validate(row) for row in rows],
    )


async def read_settings(db: AsyncSession, current_user: User) -> AiSettingsResponse:
    keys = _key_list(await keys_crud.list_keys(db, current_user.id))
    row = await settings_crud.get_settings(db, current_user.id)
    return AiSettingsResponse(
        configured=keys.configured,
        api_keys=keys.api_keys,
        default_model=await _loaded_default(db, row),
    )


def _readable(rows: list[TeacherApiKey]) -> list[str]:
    """Decrypt the keys in order, skipping any that cannot be read."""
    values = []
    for row in rows:
        try:
            values.append(decrypt_api_key(row.ciphertext))
        except RuntimeError:
            continue
    return values


async def add_api_key(
    db: AsyncSession, current_user: User, payload: ApiKeyRequest
) -> ApiKeysResponse:
    user_id = current_user.id
    await keys_crud.lock_owner(db, user_id)
    rows = await keys_crud.list_keys(db, user_id)
    if payload.api_key in _readable(rows):
        raise HTTPException(status.HTTP_409_CONFLICT, "API key already added")
    if len(rows) >= MAX_API_KEYS:
        raise HTTPException(status.HTTP_409_CONFLICT, "API key limit reached")
    added = await keys_crud.add_key(
        db,
        user_id,
        ciphertext=encrypt_api_key(payload.api_key),
        masked_key=mask_api_key(payload.api_key),
        position=rows[-1].position + 1 if rows else 0,
    )
    response = _key_list([*rows, added])
    await db.commit()
    forget_teacher_pool(user_id)
    return response


async def order_api_keys(
    db: AsyncSession, current_user: User, payload: ApiKeyOrderRequest
) -> ApiKeysResponse:
    user_id = current_user.id
    await keys_crud.lock_owner(db, user_id)
    by_id = {row.id: row for row in await keys_crud.list_keys(db, user_id)}
    if sorted(payload.key_ids) != sorted(by_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "API keys changed")
    ordered = [by_id[key_id] for key_id in payload.key_ids]
    await keys_crud.set_order(db, ordered)
    response = _key_list(ordered)
    await db.commit()
    forget_teacher_pool(user_id)
    return response


async def delete_api_key(
    db: AsyncSession, current_user: User, key_id: uuid.UUID
) -> None:
    user_id = current_user.id
    await keys_crud.lock_owner(db, user_id)
    await keys_crud.delete_key(db, user_id, key_id)
    await db.commit()
    forget_teacher_pool(user_id)


async def openrouter_api_key(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    course_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
) -> str:
    """Return the teacher's keys. The system's keys never stand in for them.

    ``course_id`` and ``topic_id`` are recorded with each call so the admin
    console can show its activity.
    """
    rows = await keys_crud.list_keys(db, user_id)
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Teacher API key is not configured",
        )
    readable = _readable(rows)
    if not readable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Teacher API key cannot be read",
        )
    first, *backups = readable
    return AttributedKey(
        first,
        user_id,
        "teacher",
        course_id,
        topic_id=topic_id,
        backups=tuple(backups),
    )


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
        return settings.OPENROUTER_DEFAULT_MODEL
    if await settings_crud.get_inquiry_model(db, selected) is None:
        raise HTTPException(
            status_code=422, detail="Saved default model is unavailable"
        )
    return selected


async def course_has_api_key(db: AsyncSession, course_id: uuid.UUID) -> bool:
    """Whether the course creator has saved a key."""
    course = await course_crud.get_course_by_id(db, course_id)
    return course is not None and bool(await keys_crud.list_keys(db, course.created_by))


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
