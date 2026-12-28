"""Settings that must stop the backend from starting."""

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, Settings

_VALID = {
    "APP_ENV": "production",
    "APP_NAME": "test",
    "APP_HOST": "127.0.0.1",
    "APP_PORT": 8000,
    "CORS_ORIGINS": ["https://example.com"],
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": "p",
    "POSTGRES_DB": "d",
    "POSTGRES_PORT": "5432",
    "REDIS_PORT": "6379",
    "JWT_SECRET_KEY": "j" * 32,
    "TEACHER_API_KEY_SECRET": "t" * 32,
    "JWT_ALGORITHM": "HS256",
    "OPENAI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
}


def _settings(**changes: object) -> Settings:
    return Settings(_env_file=None, **{**_VALID, **changes})


def test_production_settings_are_accepted() -> None:
    settings = _settings()
    assert not settings.is_local
    assert settings.cookie_secure


@pytest.mark.parametrize(
    ("name", "example"),
    [
        ("JWT_SECRET_KEY", "change_me_to_a_secure_secret_key"),
        ("TEACHER_API_KEY_SECRET", "change_me_teacher_api_key_secret_32"),
    ],
)
def test_example_secrets_only_work_locally(name: str, example: str) -> None:
    with pytest.raises(ValidationError, match=name) as caught:
        _settings(**{name: example})
    assert "input_value" not in str(caught.value)
    for local in ("development", "test"):
        assert _settings(APP_ENV=local, **{name: example}).is_local


@pytest.mark.parametrize("algorithm", ["none", "RS256", "hs256", ""])
def test_only_hmac_jwt_algorithms_are_accepted(algorithm: str) -> None:
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        _settings(JWT_ALGORITHM=algorithm)


@pytest.mark.parametrize("env", ["development", "production"])
def test_wildcard_cors_origin_is_rejected(env: str) -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        _settings(APP_ENV=env, CORS_ORIGINS=["https://example.com", "*"])


@pytest.mark.parametrize(("env", "status"), [("test", 200), ("production", 404)])
def test_api_docs_are_only_served_locally(env: str, status: int) -> None:
    # The app reads its settings on import, so each case needs a new process.
    code = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "client = TestClient(app)\n"
        "print([client.get(p).status_code"
        " for p in ('/docs', '/redoc', '/openapi.json')])\n"
    )
    variables = {**_VALID, "APP_ENV": env, "CORS_ORIGINS": "[]", "APP_PORT": "8000"}
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        env={**os.environ, **variables, "OTEL_EXPORTER_OTLP_ENDPOINT": ""},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.splitlines()[-1] == str([status] * 3)
