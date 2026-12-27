import asyncio
import json
import logging

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.schemas.incident_analysis import IncidentStatus
from app.services import incident_evidence, incident_runner
from app.services.model_client import OpenAIChatClient
from tests.fixtures.incident_analysis.fakes import (
    ANALYSIS,
    REPLIES,
    TRACE_ID,
    model_endpoint,
    tempo_and_loki,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Fixture Tempo and Loki, and a model endpoint; returns what the model received."""
    real_collect = incident_evidence.collect

    async def collect(trace_id: str):
        return await real_collect(trace_id, transport=tempo_and_loki())

    monkeypatch.setattr(incident_evidence, "collect", collect)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("sk-test"))
    monkeypatch.setattr(settings, "OPENAI_API_KEYS", SecretStr(""))
    monkeypatch.setattr(settings, "INCIDENT_ANALYSIS_MODEL", "")
    monkeypatch.setattr(incident_runner, "_incidents", {})
    monkeypatch.setattr(incident_runner, "_slots", asyncio.Semaphore(2))
    seen: list[dict] = []
    use_replies(monkeypatch, REPLIES, seen)
    return seen


def use_replies(monkeypatch: pytest.MonkeyPatch, replies: dict, seen: list) -> None:
    monkeypatch.setattr(
        incident_runner,
        "client",
        OpenAIChatClient(transport=model_endpoint(replies, seen)),
    )


async def finished(incident_id):
    await asyncio.gather(*incident_runner._tasks)
    return incident_runner.get(incident_id)


async def test_triage_picks_the_expert_and_the_script_gets_the_signature(
    sent: list[dict],
) -> None:
    incident, created = incident_runner.start(TRACE_ID)
    done = await finished(incident.id)

    assert created
    assert done.status is IncidentStatus.DONE
    assert done.evidence.trigger.route == "/api/v1/auth/register"
    assert done.analysis.location.file == "app/crud/user.py"
    assert done.script == REPLIES["incident_script"]["script"]
    assert [p["response_format"]["json_schema"]["name"] for p in sent] == [
        "incident_triage",
        "incident_expert_database_logic",
        "incident_script",
    ]
    assert {p["model"] for p in sent} == {settings.OPENAI_MODEL}
    assert all(p["response_format"]["json_schema"]["strict"] for p in sent)
    script_material = sent[2]["messages"][1]["content"]
    assert '"expected_signature_line": "HTTP 500 Internal Server Error"' in (
        script_material
    )


async def test_the_evidence_sent_to_the_model_is_the_collected_evidence(
    sent: list[dict],
) -> None:
    incident, _ = incident_runner.start(TRACE_ID)
    done = await finished(incident.id)

    material = sent[0]["messages"][1]["content"]
    body = material.removeprefix("BEGIN_DATA\n").removesuffix("\nEND_DATA")
    assert json.loads(body) == done.evidence.model_dump(mode="json")


async def test_a_running_trace_is_returned_instead_of_started_again(
    sent: list[dict],
) -> None:
    first, _ = incident_runner.start(TRACE_ID)
    again, created = incident_runner.start(TRACE_ID.upper().lower())
    await finished(first.id)
    after, created_after = incident_runner.start(TRACE_ID)
    await finished(after.id)

    assert (again.id, created) == (first.id, False)
    assert created_after and after.id != first.id
    assert len(sent) == 6


async def test_output_outside_the_schema_fails_the_analysis_and_stores_nothing(
    sent: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_replies(
        monkeypatch,
        {**REPLIES, "incident_triage": {"mode": "MODE_GUESS", "keywords": []}},
        sent,
    )

    incident, _ = incident_runner.start(TRACE_ID)
    failed = await finished(incident.id)

    assert failed.status is IncidentStatus.FAILED
    assert failed.error.startswith("分析失敗：incident_triage 的輸出不符合格式")
    assert (failed.triage, failed.analysis, failed.script) == (None, None, None)


async def test_a_script_that_does_not_parse_fails_the_analysis(
    sent: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_replies(
        monkeypatch, {**REPLIES, "incident_script": {"script": "def broken(:\n"}}, sent
    )

    incident, _ = incident_runner.start(TRACE_ID)
    failed = await finished(incident.id)

    assert failed.status is IncidentStatus.FAILED
    assert "incident_script 的輸出不符合格式：script" in failed.error


async def test_a_missing_trace_fails_while_collecting(
    sent: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def missing(trace_id: str):
        raise incident_evidence.EvidenceError("Tempo 找不到這個 trace")

    monkeypatch.setattr(incident_evidence, "collect", missing)

    incident, _ = incident_runner.start(TRACE_ID)
    failed = await finished(incident.id)

    assert failed.error == "收集證據失敗：Tempo 找不到這個 trace"
    assert sent == []


def _reports(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage().startswith("incident_report")]


async def test_a_finished_report_is_logged_whole_for_grafana(
    sent: list[dict], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.incident")

    incident, _ = incident_runner.start(TRACE_ID)
    await finished(incident.id)

    [report] = _reports(caplog)
    assert report.getMessage() == f"incident_report done {TRACE_ID}"
    assert (report.incident_id, report.analyzed_trace_id) == (
        str(incident.id),
        TRACE_ID,
    )
    assert (report.method, report.route, report.http_status) == (
        "POST",
        "/api/v1/auth/register",
        500,
    )
    assert report.mode == "MODE_DATABASE_LOGIC"
    assert report.root_cause == ANALYSIS["root_cause"]
    assert report.location == "app/crud/user.py:156 create_user"
    assert report.fix == ANALYSIS["fix"]
    assert report.expected_signature == "HTTP 500 Internal Server Error"
    assert report.script == REPLIES["incident_script"]["script"]
    assert not hasattr(report, "error")


async def test_a_failed_analysis_is_logged_with_its_reason(
    sent: list[dict], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.incident")

    async def missing(trace_id: str):
        raise incident_evidence.EvidenceError("Tempo 找不到這個 trace")

    monkeypatch.setattr(incident_evidence, "collect", missing)

    incident, _ = incident_runner.start(TRACE_ID)
    await finished(incident.id)

    [report] = _reports(caplog)
    assert report.incident_status == "failed"
    assert report.error == "收集證據失敗：Tempo 找不到這個 trace"
    assert not hasattr(report, "script")
