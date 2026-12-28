"""Schemas for a teacher's provider keys and default model."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.model_catalog import MODEL_ID_PATTERN

_MIN_KEY = 20
_MAX_KEY = 256
# topics.model_id holds 128 characters.
_MAX_MODEL_ID = 128


class DefaultModelResponse(BaseModel):
    id: str
    name: str


class ApiKeyResponse(BaseModel):
    """A stored key. The full key is never returned."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    masked_key: str
    created_at: datetime


class ApiKeysResponse(BaseModel):
    """The teacher's keys. The first is used; the others are backups, in order."""

    configured: bool
    api_keys: list[ApiKeyResponse]


class AiSettingsResponse(ApiKeysResponse):
    default_model: DefaultModelResponse | None = None


class ApiKeyRequest(BaseModel):
    api_key: str = Field(max_length=_MAX_KEY)

    @field_validator("api_key")
    @classmethod
    def usable_key(cls, value: str) -> str:
        stripped = value.strip()
        if (
            not stripped
            or any(char.isspace() for char in stripped)
            or len(stripped) < _MIN_KEY
            or len(stripped) > _MAX_KEY
        ):
            raise ValueError("invalid api key")
        return stripped


class ApiKeyOrderRequest(BaseModel):
    """Every stored key's id, first choice first."""

    key_ids: list[uuid.UUID] = Field(max_length=20)


class ModelIdRequest(BaseModel):
    """An OpenRouter model id: ``author/model``, optionally with a ``:variant``."""

    model_config = ConfigDict(str_strip_whitespace=True)

    model_id: str = Field(
        max_length=_MAX_MODEL_ID,
        pattern=MODEL_ID_PATTERN,
        examples=["openai/gpt-6-luna"],
    )


class DefaultModelRequest(ModelIdRequest):
    """The model to save. It must be the one that last passed the test."""


ModelTestReason = Literal[
    "invalid_key",
    "no_credit",
    "model_not_found",
    "unsupported_format",
    "rate_limited",
    "timeout",
    "provider_error",
]


class ModelPriceResponse(BaseModel):
    """US dollars per million tokens. Both are null when the price is unknown."""

    model_id: str
    input_price_usd: float | None = None
    output_price_usd: float | None = None


class ModelTestResponse(ModelPriceResponse):
    """``reason`` says why the test failed; it is null when ``ok``.

    The price is looked up only for a model that passed.
    """

    ok: bool
    latency_ms: int
    reason: ModelTestReason | None = None


class DefaultModelUpdateResponse(BaseModel):
    default_model: DefaultModelResponse
    message: str
