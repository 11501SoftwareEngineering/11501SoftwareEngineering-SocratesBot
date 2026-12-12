"""Reproduce an analyzed incident against a local backend.

Runs the incident's script; a crash goes back to the model to be fixed, a run
without the expected signature goes back to be rethought. Three attempts at
most; each attempt's script and output land in the directory this prints.

    make -C backend repro INCIDENT=/path/to/incident.json [BASE_URL=http://localhost:8000]

The incident JSON comes on stdin.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from app.core.config import BACKEND_DIR
from app.core.prompts import PromptStage
from app.schemas.incident_analysis import Incident, IncidentStatus, Script
from app.services.incident_runner import ModelOutputError, ask
from app.services.model_client import ModelCallError

ATTEMPTS = 3
RUNS_DIR = BACKEND_DIR / ".local" / "incident-repro"
_TAIL_CHARS = 4000


class Outcome(StrEnum):
    REPRODUCED = "reproduced"
    CRASHED = "crashed"
    NOT_REPRODUCED = "not_reproduced"


_LABEL = {
    Outcome.REPRODUCED: "重現成功",
    Outcome.CRASHED: "腳本崩潰，交給模型修正（Fix）",
    Outcome.NOT_REPRODUCED: "沒有重現，交給模型重新設計（Rethink）",
}


@dataclass(frozen=True)
class Run:
    exit_code: int | None
    stdout: str
    stderr: str

    def facts(self) -> dict:
        return {
            "exit_code": self.exit_code,
            "timed_out": self.exit_code is None,
            "stdout": self.stdout[-_TAIL_CHARS:],
            "stderr": self.stderr[-_TAIL_CHARS:],
        }


def _text(output: str | bytes | None) -> str:
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output or ""


def run_script(path: Path, env: dict[str, str], timeout_s: float) -> Run:
    """Run with only these variables: the admin's keys never reach the script."""
    try:
        done = subprocess.run(
            [sys.executable, "-I", path.name],
            cwd=path.parent,
            env={
                "PATH": os.environ.get("PATH", ""),
                "PYTHONIOENCODING": "utf-8",
                **env,
            },
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return Run(None, _text(exc.stdout), _text(exc.stderr))
    return Run(done.returncode, done.stdout, done.stderr)


def classify(run: Run, signature_line: str) -> Outcome:
    if run.exit_code not in (0, None):
        return Outcome.CRASHED
    if signature_line in (line.strip() for line in run.stdout.splitlines()):
        return Outcome.REPRODUCED
    return Outcome.NOT_REPRODUCED


async def _next_script(
    incident: Incident, script: str, run: Run, outcome: Outcome, attempt: int
) -> str:
    analysis = incident.analysis
    material = {
        "script": script,
        "run": run.facts(),
        "expected_signature_line": analysis.expected_signature.text,
    }
    if outcome is Outcome.CRASHED:
        return (await ask(PromptStage.INCIDENT_SCRIPT_FIX, material, Script)).script
    material |= {
        "expected_signature": analysis.expected_signature.model_dump(),
        "trigger": incident.evidence.trigger.model_dump(mode="json"),
        "keywords": incident.triage.keywords,
        "root_cause": analysis.root_cause,
        "attempt": attempt,
    }
    return (await ask(PromptStage.INCIDENT_SCRIPT_RETHINK, material, Script)).script


async def reproduce(
    incident: Incident, out_dir: Path, env: dict[str, str], timeout_s: float
) -> Outcome:
    signature_line = incident.analysis.expected_signature.text
    print(f"嘗試紀錄目錄：{out_dir}")
    print(f"預期訊號：{signature_line}")
    script = incident.script
    for attempt in range(1, ATTEMPTS + 1):
        folder = out_dir / f"attempt-{attempt}"
        folder.mkdir(parents=True)
        path = folder / "repro.py"
        path.write_text(script, encoding="utf-8")
        run = run_script(path, env, timeout_s)
        outcome = classify(run, signature_line)
        (folder / "output.txt").write_text(
            f"outcome: {outcome.value}\nexit_code: {run.exit_code}\n"
            f"--- stdout\n{run.stdout}\n--- stderr\n{run.stderr}",
            encoding="utf-8",
        )
        print(f"第 {attempt} 次：{_LABEL[outcome]}（exit {run.exit_code}）{folder}")
        if outcome is Outcome.REPRODUCED or attempt == ATTEMPTS:
            break
        script = await _next_script(incident, script, run, outcome, attempt)
    if outcome is not Outcome.REPRODUCED:
        print(f"{ATTEMPTS} 次都沒有重現，看 {out_dir} 裡每次的輸出")
    return outcome


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--account-id", default="dev-teacher")
    parser.add_argument("--password", default="password1")
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="每次執行的秒數上限"
    )
    args = parser.parse_args()
    if sys.stdin.isatty():
        parser.error("pipe the downloaded incident JSON on stdin")

    incident = Incident.model_validate_json(sys.stdin.read())
    if incident.status is not IncidentStatus.DONE:
        print(
            f"這個事件的狀態是 {incident.status.value}，沒有可執行的腳本",
            file=sys.stderr,
        )
        return 2
    out_dir = RUNS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{incident.id.hex[:8]}"
    env = {
        "BASE_URL": args.base_url,
        "REPRO_ACCOUNT_ID": args.account_id,
        "REPRO_PASSWORD": args.password,
    }
    try:
        outcome = asyncio.run(reproduce(incident, out_dir, env, args.timeout))
    except (ModelCallError, ModelOutputError) as exc:
        print(f"模型沒有給出可用的腳本：{getattr(exc, 'reason', exc)}", file=sys.stderr)
        return 2
    return 0 if outcome is Outcome.REPRODUCED else 1


if __name__ == "__main__":
    sys.exit(main())
