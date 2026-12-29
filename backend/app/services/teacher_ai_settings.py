"""Read and update a teacher's provider keys and default model."""

import time
import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_api_key, encrypt_api_key
from app.crud import course as course_crud
from app.crud import teacher_ai_settings as settings_crud
from app.crud import teacher_api_keys as keys_crud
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
    ModelIdRequest,
    ModelPriceResponse,
    ModelTestReason,
    ModelTestResponse,
)
from app.services.ai_usage import AttributedKey
from app.services.key_pool import forget_teacher_pool
from app.services.model_client import (
    MODEL_TEST_TASK_NAME,
    ModelCallError,
    ModelTimeoutError,
    OpenAIChatClient,
)

_MIN_MASKED = 20
MAX_API_KEYS = 10


def mask_api_key(api_key: str) -> str:
    """Return the first 3 characters, three dots, and the last 4."""
    if len(api_key) < _MIN_MASKED:
        return "..."
    return f"{api_key[:3]}...{api_key[-4:]}"


# The smallest request that still needs what every real task needs: following
# instructions and answering in a strict JSON schema.
_TEST_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"reply": {"type": "string"}, "ready": {"type": "boolean"}},
    "required": ["reply", "ready"],
}
_TEST_INSTRUCTIONS = (
    "This is a connection test. Answer with JSON only: set reply to a short "
    "greeting in the language of the data, and ready to true."
)
_FAILURES: dict[int, ModelTestReason] = {
    401: "invalid_key",
    402: "no_credit",
    429: "rate_limited",
}


async def _named(db: AsyncSession, model_id: str) -> DefaultModelResponse:
    """Suggested models have a display name; any other model shows its id."""
    model = await settings_crud.get_inquiry_model(db, model_id)
    return DefaultModelResponse(
        id=model_id, name=model_id if model is None else model.name
    )


async def _loaded_default(
    db: AsyncSession, row: TeacherAiSettings | None
) -> DefaultModelResponse:
    model_id = (
        settings.OPENROUTER_DEFAULT_MODEL
        if row is None or row.default_model_id is None
        else row.default_model_id
    )
    return await _named(db, model_id)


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


def _test_failure(exc: ModelCallError) -> ModelTestReason:
    if isinstance(exc, ModelTimeoutError):
        return "timeout"
    if exc.reason == "key_limit":
        return "no_credit"
    if exc.reason == "model_not_found":
        return "model_not_found"
    # 200 means the model answered, but not with the JSON it was asked for.
    if exc.reason == "unsupported_parameter" or exc.status_code == 200:
        return "unsupported_format"
    return _FAILURES.get(exc.status_code or 0, "provider_error")


async def _price(client: OpenAIChatClient, model_id: str) -> ModelPriceResponse:
    price = await client.lookup_price(model_id)
    if price is None:
        return ModelPriceResponse(model_id=model_id)
    return ModelPriceResponse(
        model_id=model_id, input_price_usd=price[0], output_price_usd=price[1]
    )


async def test_model(
    db: AsyncSession, current_user: User, payload: ModelIdRequest
) -> ModelTestResponse:
    """Check the public listing, then send one small real request.

    The listing is free, so a model that cannot work costs nothing and leaves no
    failed call in the usage records. A pass is recorded, which lets the teacher save that model as the default.

    Raises:
        HTTPException: 409 if the teacher has no key; 503 if none can be read.
    """
    user_id, model_id = current_user.id, payload.model_id
    api_key = await openrouter_api_key(db, user_id)
    # Do not hold a database transaction during the model call.
    await db.commit()
    reason: ModelTestReason | None = None
    started = time.perf_counter()
    client = OpenAIChatClient()
    try:
        refusal = await client.lookup_refusal(model_id)
        if refusal is not None:
            raise ModelCallError(None, reason=refusal)
        answer = await client.complete_object(
            name=MODEL_TEST_TASK_NAME,
            schema=_TEST_SCHEMA,
            instructions=_TEST_INSTRUCTIONS,
            material="你好",
            model=model_id,
            api_key=api_key,
        )
        reply, ready = answer.get("reply"), answer.get("ready")
        # The right shape is not enough: the model must also do what it was asked.
        if (
            set(answer) != {"reply", "ready"}
            or not (isinstance(reply, str) and reply.strip())
            or ready is not True
        ):
            raise ModelCallError(200)
    except ModelCallError as exc:
        reason = _test_failure(exc)
    latency_ms = round((time.perf_counter() - started) * 1000)
    if reason is not None:
        return ModelTestResponse(
            ok=False, model_id=model_id, latency_ms=latency_ms, reason=reason
        )
    await settings_crud.set_tested_model(db, user_id, model_id)
    await db.commit()
    price = await _price(client, model_id)
    return ModelTestResponse(ok=True, latency_ms=latency_ms, **price.model_dump())


async def set_default_model(
    db: AsyncSession, current_user: User, payload: DefaultModelRequest
) -> DefaultModelUpdateResponse:
    if not await settings_crud.set_default_model(db, current_user.id, payload.model_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Model has not passed the test",
        )
    await db.commit()
    return DefaultModelUpdateResponse(
        default_model=await _named(db, payload.model_id),
        message="Default model updated",
    )


async def effective_default_model(db: AsyncSession, teacher_id: uuid.UUID) -> str:
    """The model the teacher saved, otherwise the server default."""
    row = await settings_crud.get_settings(db, teacher_id)
    selected = None if row is None else row.default_model_id
    return selected or settings.OPENROUTER_DEFAULT_MODEL


async def read_default_model_price(
    db: AsyncSession, current_user: User
) -> ModelPriceResponse:
    """Look up the current list price of the teacher's default model, for free."""
    model_id = await effective_default_model(db, current_user.id)
    # Do not hold a database transaction during the lookup.
    await db.commit()
    return await _price(OpenAIChatClient(), model_id)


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
