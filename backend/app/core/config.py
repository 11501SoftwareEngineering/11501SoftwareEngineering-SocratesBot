from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BeforeValidator,
    Field,
    SecretStr,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

NonEmptyStr = Annotated[str, Field(min_length=1)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # A startup error is logged, and its input can contain secrets.
        hide_input_in_errors=True,
    )

    # App
    APP_ENV: NonEmptyStr
    APP_NAME: NonEmptyStr
    APP_HOST: NonEmptyStr
    APP_PORT: int
    CORS_ORIGINS: list[str]
    # Opt-in: after migrations in development lifespan, load core seed packs.
    SEED_DEV_DATA: bool = False
    # Optional comma-separated seed pack names (empty → default core packs).
    SEED_PACKS: str = ""

    # Debug output is explicit and development-only.
    SQL_ECHO: bool = False
    AI_TRACE_ENABLED: bool = False

    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""

    # Database (PostgreSQL)
    POSTGRES_USER: Annotated[SecretStr, Field(min_length=1)]
    POSTGRES_DB: Annotated[SecretStr, Field(min_length=1)]
    POSTGRES_PASSWORD: Annotated[SecretStr, Field(min_length=1)]
    POSTGRES_HOST: Annotated[SecretStr, Field(min_length=1)] = "localhost"
    POSTGRES_PORT: Annotated[SecretStr, Field(min_length=1)] = 5432

    @computed_field
    def DATABASE_URL(self) -> SecretStr:
        user = self.POSTGRES_USER.get_secret_value()
        password = self.POSTGRES_PASSWORD.get_secret_value()
        db = self.POSTGRES_DB.get_secret_value()
        host = self.POSTGRES_HOST.get_secret_value()
        port = self.POSTGRES_PORT.get_secret_value()
        return SecretStr(f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{db}")

    # Redis
    REDIS_HOST: Annotated[SecretStr, Field(min_length=1)] = "localhost"
    REDIS_PORT: Annotated[SecretStr, Field(min_length=1)] = 6379

    @computed_field
    def REDIS_URL(self) -> SecretStr:
        host = self.REDIS_HOST.get_secret_value()
        port = self.REDIS_PORT.get_secret_value()
        return SecretStr(f"redis://{host}:{port}/0")

    # Security & JWT
    JWT_SECRET_KEY: Annotated[SecretStr, Field(min_length=32)]
    # Encrypts a teacher's OpenRouter key at rest. Losing it makes stored keys unreadable.
    TEACHER_API_KEY_SECRET: Annotated[SecretStr, Field(min_length=32)]
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"]
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REFRESH_REUSE_GRACE_SECONDS: int = 3
    # Login brute-force: max failed attempts per account and per IP in the window.
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 900
    # Teacher-side AI endpoints: calls per user, shared by all five endpoints.
    TEACHER_AI_RATE_LIMIT_PER_MINUTE: int = Field(default=10, ge=1)
    TEACHER_AI_RATE_LIMIT_PER_DAY: int = Field(default=200, ge=1)
    DEFAULT_LANGUAGE_CODE: NonEmptyStr = "zh-TW"
    # Cookie flags: SameSite=None for cross-origin SPA; Secure off in development.
    COOKIE_SAMESITE: NonEmptyStr = "none"

    # LLM API via OpenRouter. The model id stays in server config; clients never send or read it.
    # Stripped: whitespace in a header value fails the request and puts the key in its span.
    OPENAI_API_KEY: Annotated[SecretStr, BeforeValidator(str.strip)]
    OPENAI_API_KEYS: SecretStr = SecretStr("")
    ANTHROPIC_API_KEY: SecretStr
    OPENAI_MODEL: NonEmptyStr = "openai/gpt-6-luna"
    # Legacy configuration compatibility; course validity uses the activity model.
    OPENAI_VALIDITY_MODEL: NonEmptyStr = "openai/gpt-6-luna"
    OPENAI_BASE_URL: NonEmptyStr = "https://openrouter.ai/api/v1"
    # AI incident analysis (admin console): where the backend reads its own traces and logs.
    INCIDENT_ANALYSIS_TEMPO_URL: NonEmptyStr = "http://localhost:3200"
    INCIDENT_ANALYSIS_LOKI_URL: NonEmptyStr = "http://localhost:3100"
    # Empty: the bot's OPENAI_MODEL.
    INCIDENT_ANALYSIS_MODEL: str = ""
    INCIDENT_ANALYSIS_MAX_CONCURRENT: int = Field(default=2, ge=1)
    DIALOGUE_CONTEXT_TOKEN_BUDGET: int = Field(default=18_000, ge=1_024)
    REPORT_CONTEXT_TOKEN_BUDGET: int = Field(default=32_000, ge=1_024)
    # Raw AI request/response bodies kept for the admin console, then deleted.
    AI_PAYLOAD_RETENTION_DAYS: int = Field(default=30, ge=1)

    @field_validator("CORS_ORIGINS")
    @classmethod
    def _no_wildcard_origin(cls, value: list[str]) -> list[str]:
        # Credentials are allowed, so "*" would trust every website.
        if "*" in value:
            raise ValueError('CORS_ORIGINS must list exact origins, not "*"')
        return value

    @model_validator(mode="after")
    def _no_example_secrets_when_deployed(self) -> Self:
        for name in ("JWT_SECRET_KEY", "TEACHER_API_KEY_SECRET"):
            secret = getattr(self, name).get_secret_value()
            if not self.is_local and "change_me" in secret:
                raise ValueError(f"{name} still has the value from .env.example")
        return self

    @model_validator(mode="after")
    def _default_language_must_be_supported(self) -> Self:
        # Late import: locales must not pull settings at module import time.
        from app.core.locales import SUPPORTED_LOCALES

        if self.DEFAULT_LANGUAGE_CODE not in SUPPORTED_LOCALES:
            msg = (
                f"DEFAULT_LANGUAGE_CODE must be one of "
                f"{sorted(SUPPORTED_LOCALES)}, got {self.DEFAULT_LANGUAGE_CODE!r}"
            )
            raise ValueError(msg)
        return self

    @property
    def is_local(self) -> bool:
        """Local development or tests, not a deployed server."""
        return self.APP_ENV in {"development", "test"}

    @property
    def cookie_secure(self) -> bool:
        """HttpOnly auth cookies use Secure except local/dev/test HTTP."""
        return not self.is_local


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
