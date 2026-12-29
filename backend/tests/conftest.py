import os
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

if not (Path(__file__).resolve().parents[1] / ".env").is_file():
    for key, value in {
        "APP_ENV": "test",
        "APP_NAME": "test",
        "APP_HOST": "127.0.0.1",
        "APP_PORT": "8000",
        "CORS_ORIGINS": "[]",
        "POSTGRES_USER": "postgres",
        "POSTGRES_PASSWORD": "postgres",
        "POSTGRES_DB": "postgres",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": "5432",
        "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres",
        "REDIS_HOST": "localhost",
        "REDIS_PORT": "6379",
        "REDIS_URL": "redis://localhost:6379/0",
        "JWT_SECRET_KEY": "test-only-jwt-secret-key-for-tests",
        "TEACHER_API_KEY_SECRET": "test-only-teacher-api-key-secret-32",
        "JWT_ALGORITHM": "HS256",
        "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
        "OPENROUTER_API_KEYS": "",
    }.items():
        os.environ.setdefault(key, value)
os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = ""


def messages_and_fields(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(f"{r.getMessage()} {vars(r)}" for r in caplog.records)


@pytest.fixture(autouse=True)
def fake_server_key_pool(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Use a fake system key, never the one in ``.env``.

    Cooldowns are dropped so one test's 429 does not block another's calls.
    """
    from pydantic import SecretStr

    from app.core.config import settings
    from app.services.key_pool import _pool_for

    monkeypatch.setattr(settings, "OPENROUTER_API_KEYS", SecretStr("sk-test-system"))
    _pool_for.cache_clear()
    yield
    _pool_for.cache_clear()


@pytest.fixture(autouse=True)
def no_presence_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep test users out of the real Redis presence sets.

    ``.env`` may point at the dev Redis, where test users would show up as
    online in Grafana. tests/unit/test_presence.py tests presence directly.
    """
    monkeypatch.setattr("app.api.deps.touch_presence", lambda user: None)
    monkeypatch.setattr("app.services.auth.forget_presence", lambda user_id: None)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from app.core.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "APP_ENV", "test")

    async def skip_reclaim() -> None:
        return None

    async def skip_watch() -> None:
        return None

    # This client has no migrated schema. A real start still scans.
    monkeypatch.setattr("app.main.reclaim_open_attempts", skip_reclaim)
    monkeypatch.setattr("app.main.watch_leases", skip_watch)
    monkeypatch.setattr("app.main.watch_presence", skip_watch)
    monkeypatch.setattr("app.main.watch_payload_retention", skip_watch)
    previous_overrides = app.dependency_overrides.copy()

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.fixture
def telemetry() -> Iterator[SimpleNamespace]:
    from opentelemetry import trace
    from opentelemetry.logs import get_logger_provider
    from opentelemetry.sdk.logs.export import (
        InMemoryLogRecordExporter,
        SimpleLogRecordProcessor,
    )
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    import app.main  # noqa: F401

    spans, logs = InMemorySpanExporter(), InMemoryLogRecordExporter()
    trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(spans))
    get_logger_provider().add_log_record_processor(SimpleLogRecordProcessor(logs))
    yield SimpleNamespace(spans=spans, logs=logs)
    spans.shutdown()
    logs.shutdown()
