import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ActiveUser, TeacherUser, get_db, limit_teacher_ai
from app.api.openapi_responses import (
    DEFAULT_MODEL_RESPONSES,
    MODEL_TEST_RESPONSES,
    PREFERENCES_UPDATE_RESPONSES,
)
from app.schemas.ai_usage import AiUsageResponse
from app.schemas.auth import CurrentUserResponse
from app.schemas.preferences import (
    PreferencesUpdateRequest,
    PreferencesUpdateResponse,
)
from app.schemas.teacher_ai_settings import (
    AiSettingsResponse,
    ApiKeyOrderRequest,
    ApiKeyRequest,
    ApiKeysResponse,
    DefaultModelRequest,
    DefaultModelUpdateResponse,
    ModelIdRequest,
    ModelPriceResponse,
    ModelTestResponse,
)
from app.services import ai_usage as ai_usage_service
from app.services import auth as auth_service
from app.services import preferences as preferences_service
from app.services import teacher_ai_settings as teacher_ai_settings_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=CurrentUserResponse)
async def read_me(current_user: ActiveUser) -> CurrentUserResponse:
    """Return the authenticated user's profile.

    Args:
        current_user: Authenticated user (password-change gate applies;
            ``/me`` is exempt).

    Returns:
        ``CurrentUserResponse`` for the current user.

    Raises:
        AuthRequired: 401 if unauthenticated.
        HTTPException: 403 if password change is required on a non-exempt path.
    """
    return await auth_service.get_current_user_profile(current_user)


@router.patch(
    "/me/preferences",
    response_model=PreferencesUpdateResponse,
    responses=PREFERENCES_UPDATE_RESPONSES,
)
async def update_preferences(
    payload: PreferencesUpdateRequest,
    current_user: ActiveUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PreferencesUpdateResponse:
    """Update the authenticated user's preferred UI language.

    Exempt from the must-change-password gate so users can switch language
    before completing forced password change.

    Only canonical ``zh-TW`` / ``en`` / ``es`` are accepted (dropdown values);
    anything else returns 400 ``Invalid language code``.
    """
    return await preferences_service.update_preferences(db, current_user, payload)


@router.get("/me/ai/settings", response_model=AiSettingsResponse)
async def read_ai_settings(
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AiSettingsResponse:
    """Return the masked keys, first choice first, and the default model."""
    return await teacher_ai_settings_service.read_settings(db, current_user)


@router.post(
    "/me/ai/api-keys",
    response_model=ApiKeysResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_ai_api_key(
    payload: ApiKeyRequest,
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiKeysResponse:
    """Add a provider key as the last backup and return the masked list.

    409 if the key is already stored or the teacher has the maximum number.
    """
    return await teacher_ai_settings_service.add_api_key(db, current_user, payload)


@router.put("/me/ai/api-keys/order", response_model=ApiKeysResponse)
async def order_ai_api_keys(
    payload: ApiKeyOrderRequest,
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiKeysResponse:
    """Set the order the keys are tried in. 409 if the stored keys have changed."""
    return await teacher_ai_settings_service.order_api_keys(db, current_user, payload)


@router.delete("/me/ai/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ai_api_key(
    key_id: uuid.UUID,
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Remove one stored key. A key that is already gone is still 204."""
    await teacher_ai_settings_service.delete_api_key(db, current_user, key_id)


@router.post(
    "/me/ai/model/test",
    response_model=ModelTestResponse,
    responses=MODEL_TEST_RESPONSES,
    dependencies=[Depends(limit_teacher_ai)],
)
async def test_ai_model(
    payload: ModelIdRequest,
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelTestResponse:
    """Test any OpenRouter model with one small paid request on the teacher's key.

    A model that fails is still 200: ``ok`` is false and ``reason`` says why.
    """
    return await teacher_ai_settings_service.test_model(db, current_user, payload)


@router.patch(
    "/me/ai/model",
    response_model=DefaultModelUpdateResponse,
    responses=DEFAULT_MODEL_RESPONSES,
)
async def update_default_model(
    payload: DefaultModelRequest,
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DefaultModelUpdateResponse:
    """Save the model that last passed the test as the default for new topics.

    422 for any other model. Existing topics stay unchanged.
    """
    return await teacher_ai_settings_service.set_default_model(
        db, current_user, payload
    )


@router.get("/me/ai/model/price", response_model=ModelPriceResponse)
async def read_default_model_price(
    current_user: TeacherUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelPriceResponse:
    """Return OpenRouter's current list price of the default model.

    Both prices are null when OpenRouter has no fixed price or cannot be reached.
    """
    return await teacher_ai_settings_service.read_default_model_price(db, current_user)


@router.get("/me/ai/usage", response_model=AiUsageResponse)
async def read_ai_usage(
    current_user: TeacherUser, db: Annotated[AsyncSession, Depends(get_db)]
) -> AiUsageResponse:
    """Aggregate the course owner's actual outbound requests for the current UTC month.

    Includes retries and failed/invalid completions. Unknown usage/cost is null.
    No historical provider-account imports or unrelated-account usage is included.
    """
    return await ai_usage_service.read_month(db, current_user.id)
