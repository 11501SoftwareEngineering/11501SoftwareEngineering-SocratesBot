import asyncio
import json

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.schemas.incident_analysis import Analysis, Incident, Triage
from app.services import incident_runner
from app.services.incident_evidence import collect
from app.services.model_client import OpenAIChatClient
from scripts.repro_incident import Outcome, reproduce
from tests.fixtures.incident_analysis.fakes import (
    ANALYSIS,
    TRACE_ID,
    TRIAGE,
    model_endpoint,
    tempo_and_loki,
)

pytestmark = pytest.mark.anyio

SIGNATURE = "HTTP 500 Internal Server Error"
REPRODUCES = f"print('POST /api/v1/auth/register 500 Internal Server Error')\nprint({SIGNATURE!r})\n"
CRASHES = "import httpx\nhttpx.get_the_wrong_name()\n"
MISSES = "print('POST /api/v1/auth/register 200')\n"
ENV = {
    "BASE_URL": "http://localhost:8000",
    "REPRO_ACCOUNT_ID": "dev-teacher",
    "REPRO_PASSWORD": "password1",
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _incident(script: str) -> Incident:
    evidence = await collect(TRACE_ID, transport=tempo_and_loki())
    queued = Incident(trace_id=TRACE_ID)
    return (
        queued.advance()
        .advance(evidence=evidence)
        .advance(
            triage=Triage.model_validate(TRIAGE),
            analysis=Analysis.model_validate(ANALYSIS),
            script=script,
        )
    )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch):
    """Answer fix and rethink with the given scripts; return what was asked."""
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("sk-test"))
    monkeypatch.setattr(settings, "OPENAI_API_KEYS", SecretStr(""))
    asked: list[dict] = []

    def answer(fix: str = REPRODUCES, rethink: str = REPRODUCES) -> list[dict]:
        replies = {
            "incident_script_fix": {"script": fix},
            "incident_script_rethink": {"script": rethink},
        }
        monkeypatch.setattr(
            incident_runner,
            "client",
            OpenAIChatClient(transport=model_endpoint(replies, asked)),
        )
        return asked

    return answer


def _asked(payloads: list[dict]) -> list[str]:
    return [p["response_format"]["json_schema"]["name"] for p in payloads]


async def test_a_script_that_reproduces_stops_after_one_attempt(
    tmp_path, model
) -> None:
    asked = model()

    outcome = await reproduce(await _incident(REPRODUCES), tmp_path, ENV, 30)

    assert outcome is Outcome.REPRODUCED
    assert asked == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["attempt-1"]
    assert "outcome: reproduced" in (tmp_path / "attempt-1" / "output.txt").read_text()


async def test_a_crash_goes_to_fix_with_the_traceback(tmp_path, model) -> None:
    asked = model(fix=REPRODUCES)

    outcome = await reproduce(await _incident(CRASHES), tmp_path, ENV, 30)

    assert outcome is Outcome.REPRODUCED
    assert _asked(asked) == ["incident_script_fix"]
    material = json.loads(
        asked[0]["messages"][1]["content"]
        .removeprefix("BEGIN_DATA\n")
        .removesuffix("\nEND_DATA")
    )
    assert material["script"] == CRASHES
    assert "AttributeError" in material["run"]["stderr"]
    assert (tmp_path / "attempt-2" / "repro.py").read_text() == REPRODUCES


async def test_a_run_without_the_signature_goes_to_rethink(tmp_path, model) -> None:
    asked = model(rethink=REPRODUCES)

    outcome = await reproduce(await _incident(MISSES), tmp_path, ENV, 30)

    assert outcome is Outcome.REPRODUCED
    assert _asked(asked) == ["incident_script_rethink"]
    material = json.loads(
        asked[0]["messages"][1]["content"]
        .removeprefix("BEGIN_DATA\n")
        .removesuffix("\nEND_DATA")
    )
    assert material["expected_signature_line"] == SIGNATURE
    assert material["run"]["stdout"] == "POST /api/v1/auth/register 200\n"


async def test_three_attempts_at_most(tmp_path, model) -> None:
    asked = model(fix=MISSES, rethink=CRASHES)

    outcome = await reproduce(await _incident(CRASHES), tmp_path, ENV, 30)

    assert outcome is Outcome.CRASHED
    assert _asked(asked) == ["incident_script_fix", "incident_script_rethink"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "attempt-1",
        "attempt-2",
        "attempt-3",
    ]


async def test_the_script_sees_only_its_own_variables(
    tmp_path, model, monkeypatch
) -> None:
    model()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-must-not-leak")
    shows_env = (
        "import os, sys\n"
        "print(sorted(k for k in os.environ if k not in ('PATH', 'PYTHONIOENCODING', 'LC_CTYPE', '__CF_USER_TEXT_ENCODING')))\n"
        f"print({SIGNATURE!r})\n"
    )

    await reproduce(await _incident(shows_env), tmp_path, ENV, 30)

    output = (tmp_path / "attempt-1" / "output.txt").read_text()
    assert "['BASE_URL', 'REPRO_ACCOUNT_ID', 'REPRO_PASSWORD']" in output
    assert "sk-must-not-leak" not in output


async def test_a_script_that_hangs_counts_as_not_reproduced(tmp_path, model) -> None:
    asked = model(rethink=REPRODUCES)
    hangs = "import time\ntime.sleep(30)\n"

    outcome = await asyncio.wait_for(
        reproduce(await _incident(hangs), tmp_path, ENV, 0.5), timeout=20
    )

    assert outcome is Outcome.REPRODUCED
    assert _asked(asked) == ["incident_script_rethink"]
