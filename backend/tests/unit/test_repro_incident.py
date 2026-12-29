import asyncio
import io
import json
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import settings
from app.schemas.incident_analysis import Analysis, Incident, Triage
from app.services import incident_runner
from app.services.incident_evidence import collect
from app.services.model_client import OpenAIChatClient
from scripts import repro_incident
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


def yes(path: Path) -> bool:
    return True


async def _incident(script: str, analysis: dict = ANALYSIS) -> Incident:
    evidence = await collect(TRACE_ID, transport=tempo_and_loki())
    queued = Incident(trace_id=TRACE_ID)
    return (
        queued.advance()
        .advance(evidence=evidence)
        .advance(
            triage=Triage.model_validate(TRIAGE),
            analysis=Analysis.model_validate(analysis),
            script=script,
        )
    )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch):
    """Answer fix and rethink with the given scripts; return what was asked."""
    monkeypatch.setattr(settings, "OPENROUTER_API_KEYS", SecretStr("sk-test"))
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

    outcome = await reproduce(
        await _incident(REPRODUCES), tmp_path, ENV, 30, approve=yes
    )

    assert outcome is Outcome.REPRODUCED
    assert asked == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["attempt-1"]
    assert "outcome: reproduced" in (tmp_path / "attempt-1" / "output.txt").read_text()


async def test_a_crash_goes_to_fix_with_the_traceback(tmp_path, model) -> None:
    asked = model(fix=REPRODUCES)
    shown: list[str] = []

    def approve(path: Path) -> bool:
        shown.append(path.read_text())
        return True

    outcome = await reproduce(
        await _incident(CRASHES), tmp_path, ENV, 30, approve=approve
    )

    assert outcome is Outcome.REPRODUCED
    assert shown == [CRASHES, REPRODUCES]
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

    outcome = await reproduce(await _incident(MISSES), tmp_path, ENV, 30, approve=yes)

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

    outcome = await reproduce(await _incident(CRASHES), tmp_path, ENV, 30, approve=yes)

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
    monkeypatch.setenv("OPENROUTER_API_KEYS", "sk-must-not-leak")
    monkeypatch.setenv("SYSTEMROOT", "needed-on-windows")
    shows_env = (
        "import os, sys\n"
        "print(sorted(k for k in os.environ if k not in ('PATH', 'LC_CTYPE', '__CF_USER_TEXT_ENCODING')))\n"
        f"print({SIGNATURE!r})\n"
    )

    await reproduce(await _incident(shows_env), tmp_path, ENV, 30, approve=yes)

    output = (tmp_path / "attempt-1" / "output.txt").read_text()
    assert "['BASE_URL', 'REPRO_ACCOUNT_ID', 'REPRO_PASSWORD', 'SYSTEMROOT']" in output
    assert "sk-must-not-leak" not in output


def test_script_output_is_utf8_whatever_the_locale(tmp_path) -> None:
    script = tmp_path / "repro.py"
    script.write_text("print('欄位錯誤 → 😀')\n", encoding="utf-8")

    run = repro_incident.run_script(script, {"LC_ALL": "zh_TW.Big5"}, 30)

    assert (run.exit_code, run.stdout) == (0, "欄位錯誤 → 😀\n")


@pytest.mark.parametrize(("typed", "code"), [("y\n", 0), ("\n", 1), ("", 1)])
async def test_the_command_reads_the_file_and_asks_on_stdin(
    tmp_path, monkeypatch, typed: str, code: int
) -> None:
    incident = tmp_path / "事件.json"
    incident.write_text(
        (await _incident(REPRODUCES)).model_dump_json(), encoding="utf-8"
    )
    monkeypatch.setattr(repro_incident, "BACKEND_DIR", tmp_path / "backend")
    monkeypatch.setattr(repro_incident, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(sys, "argv", ["repro_incident", str(incident)])
    monkeypatch.setattr(sys, "stdin", io.StringIO(typed))

    assert await asyncio.to_thread(repro_incident.main) == code


def test_a_file_outside_the_repo_is_not_read(tmp_path, monkeypatch, capsys) -> None:
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    (tmp_path / "outside.json").write_text("{}")
    (repo / "link.json").symlink_to(tmp_path / "outside.json")
    monkeypatch.setattr(repro_incident, "BACKEND_DIR", repo / "backend")

    for path in (repo / ".." / "outside.json", repo / "link.json"):
        monkeypatch.setattr(sys, "argv", ["repro_incident", str(path)])
        with pytest.raises(SystemExit):
            repro_incident.main()
        assert "事件 JSON 要放在" in capsys.readouterr().err


def test_a_path_that_is_not_there_is_reported(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["repro_incident", "<路徑>"])

    with pytest.raises(SystemExit):
        repro_incident.main()

    assert "無法讀取事件 JSON" in capsys.readouterr().err


async def test_a_script_that_hangs_counts_as_not_reproduced(tmp_path, model) -> None:
    asked = model(rethink=REPRODUCES)
    hangs = "import time\ntime.sleep(30)\n"

    outcome = await asyncio.wait_for(
        reproduce(await _incident(hangs), tmp_path, ENV, 0.5, approve=yes), timeout=20
    )

    assert outcome is Outcome.REPRODUCED
    assert _asked(asked) == ["incident_script_rethink"]


async def test_a_script_runs_only_once_approved(tmp_path, model) -> None:
    asked = model()
    writes_a_file = "open('ran', 'w').close()\n"

    outcome = await reproduce(
        await _incident(writes_a_file), tmp_path, ENV, 30, approve=lambda path: False
    )

    assert outcome is Outcome.DECLINED
    assert asked == []
    assert sorted(p.name for p in (tmp_path / "attempt-1").iterdir()) == ["repro.py"]


async def test_the_signature_is_one_stripped_line(tmp_path, model) -> None:
    asked = model()
    padded = {
        **ANALYSIS,
        "expected_signature": {
            "status_code": 500,
            "error_fragment": " Internal Server Error\n",
        },
    }

    outcome = await reproduce(
        await _incident(REPRODUCES, padded), tmp_path, ENV, 30, approve=yes
    )

    assert outcome is Outcome.REPRODUCED
    assert asked == []
    two_lines = {"status_code": 500, "error_fragment": '{"detail":\n"x"}'}
    with pytest.raises(ValidationError, match="must be one line"):
        Analysis.model_validate({**ANALYSIS, "expected_signature": two_lines})


def test_the_backend_must_be_on_this_machine(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["repro_incident", "x.json", "--base-url", "https://socrates.example.org"],
    )

    with pytest.raises(SystemExit) as exited:
        repro_incident.main()

    assert exited.value.code == 2
    assert "--base-url must point at this machine" in capsys.readouterr().err
