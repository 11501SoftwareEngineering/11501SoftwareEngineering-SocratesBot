"""Schemas for a teacher's provider keys and default model."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

_MIN_KEY = 20
_MAX_KEY = 256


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


class DefaultModelRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=256)


class DefaultModelUpdateResponse(BaseModel):
    default_model: DefaultModelResponse
    message: str
