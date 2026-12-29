"""AI incident analysis jobs.

Nothing is written to the database. A running analysis lives in this process's
memory, and each finished one is logged whole as ``incident_report``: Loki keeps
the reports and Grafana's AI 事件分析 dashboard shows them. A restart loses the
analyses still running.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.prompts import PromptStage, prompt_for
from app.schemas.incident_analysis import (
    ACTIVE_STATUSES,
    Analysis,
    Evidence,
    Incident,
    Mode,
    ModelOutput,
    Script,
    Triage,
)
from app.services import ai_diagnostics, ai_usage, incident_evidence
from app.services.model_client import (
    ModelCallError,
    ModelTimeoutError,
    OpenAIChatClient,
)

logger = logging.getLogger("app.incident")
client = OpenAIChatClient()
EXPERTS = {mode: PromptStage(f"incident_expert_{mode.name.lower()}") for mode in Mode}
KEEP_FOR = timedelta(hours=1)
MAX_KEPT = 100

_incidents: dict[UUID, Incident] = {}
_tasks: set[asyncio.Task] = set()
_slots = asyncio.Semaphore(settings.INCIDENT_ANALYSIS_MAX_CONCURRENT)


class ModelOutputError(Exception):
    """The model answered, but not in the shape its prompt asks for."""


async def ask[Output: ModelOutput](
    stage: PromptStage, material: dict, output: type[Output]
) -> Output:
    prompt = prompt_for(stage)
    parsed = await client.complete_object(
        name=stage.value,
        schema=output.model_json_schema(),
        instructions=prompt.instructions,
        material=json.dumps(material, ensure_ascii=False),
        model=settings.INCIDENT_ANALYSIS_MODEL or settings.OPENROUTER_DEFAULT_MODEL,
        max_tokens=prompt.max_output_tokens,
        api_key=ai_usage.SYSTEM_KEY,
    )
    try:
        return output.model_validate(parsed)
    except ValidationError as exc:
        ai_diagnostics.validation_failure(stage.value, exc)
        fields = "、".join(
            ".".join(map(str, error["loc"])) or "(root)"
            for error in exc.errors(include_input=False)[:5]
        )
        raise ModelOutputError(f"{stage.value} 的輸出不符合格式：{fields}") from None


def _dump(model: BaseModel) -> dict:
    return model.model_dump(mode="json")


async def analyze(evidence: Evidence) -> tuple[Triage, Analysis, str]:
    triage = await ask(PromptStage.INCIDENT_TRIAGE, _dump(evidence), Triage)
    analysis = await ask(
        EXPERTS[triage.mode],
        {"triage": _dump(triage), "evidence": _dump(evidence)},
        Analysis,
    )
    script = await ask(
        PromptStage.INCIDENT_SCRIPT,
        {
            "triage": _dump(triage),
            "analysis": _dump(analysis),
            "trigger": _dump(evidence.trigger),
            "expected_signature_line": analysis.expected_signature.text,
        },
        Script,
    )
    return triage, analysis, script.script


def _describe(exc: Exception) -> str:
    match exc:
        case incident_evidence.EvidenceError() | ModelOutputError():
            return str(exc)
        case ModelTimeoutError():
            return "模型呼叫逾時"
        case ModelCallError():
            return f"模型呼叫失敗（{exc.reason}）"
        case httpx.HTTPError():
            return f"無法讀取 Tempo 或 Loki（{type(exc).__name__}）"
    logger.exception("incident analysis crashed")
    return f"{type(exc).__name__}: {exc}"


def report_fields(incident: Incident) -> dict[str, str | int]:
    """The whole report as log attributes: Loki keeps reports, Grafana shows them."""
    trigger = incident.evidence.trigger if incident.evidence else None
    triage, analysis = incident.triage, incident.analysis
    fields = {
        "incident_id": str(incident.id),
        "analyzed_trace_id": incident.trace_id,
        "incident_status": incident.status.value,
        "error": incident.error,
        "method": trigger.method if trigger else None,
        "route": trigger.route if trigger else None,
        "http_status": trigger.status_code if trigger else None,
        "mode": triage.mode.value if triage else None,
        "primary_error": triage.primary_error if triage else None,
    }
    if analysis:
        location = analysis.location
        fields |= {
            "category": analysis.category,
            "root_cause": analysis.root_cause,
            "location": f"{location.file}:{location.line} {location.function}",
            "fix": analysis.fix,
            "verification": "\n".join(analysis.verification),
            "expected_signature": analysis.expected_signature.text,
            "script": incident.script,
        }
    return {key: value for key, value in fields.items() if value is not None}


def _report(incident: Incident) -> None:
    logger.info(
        "incident_report %s %s",
        incident.status.value,
        incident.trace_id,
        extra=report_fields(incident),
    )


@ai_diagnostics.job_scope("incident_analysis")
async def _run(incident_id: UUID) -> None:
    async with _slots:
        incident = _incidents[incident_id]
        try:
            incident = _incidents[incident_id] = incident.advance()
            evidence = await incident_evidence.collect(incident.trace_id)
            incident = _incidents[incident_id] = incident.advance(evidence=evidence)
            triage, analysis, script = await analyze(evidence)
            incident = incident.advance(triage=triage, analysis=analysis, script=script)
        except Exception as exc:
            incident = incident.fail(_describe(exc))
        _incidents[incident_id] = incident
        _report(incident)


def _prune(now: datetime) -> None:
    finished = sorted(
        (i for i in _incidents.values() if i.finished_at is not None),
        key=lambda incident: incident.created_at,
    )
    for incident in finished:
        if len(_incidents) > MAX_KEPT or now - incident.finished_at > KEEP_FOR:
            del _incidents[incident.id]


def start(trace_id: str) -> tuple[Incident, bool]:
    """Queue an analysis, or return the one already running for this trace."""
    _prune(datetime.now(UTC))
    running = next(
        (
            incident
            for incident in _incidents.values()
            if incident.trace_id == trace_id and incident.status in ACTIVE_STATUSES
        ),
        None,
    )
    if running is not None:
        return running, False
    incident = Incident(trace_id=trace_id)
    _incidents[incident.id] = incident
    task = asyncio.get_running_loop().create_task(_run(incident.id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return incident, True


def get(incident_id: UUID) -> Incident | None:
    return _incidents.get(incident_id)
