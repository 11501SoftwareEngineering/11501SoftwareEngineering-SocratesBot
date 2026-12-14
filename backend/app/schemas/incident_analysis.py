"""AI incident analysis: evidence from one trace, and what the model returns about it."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

TraceId = Annotated[
    str,
    BeforeValidator(
        lambda value: value.strip().lower() if isinstance(value, str) else value
    ),
    StringConstraints(pattern=r"^[0-9a-f]{32}$"),
]


class IncidentStatus(StrEnum):
    QUEUED = "queued"
    COLLECTING = "collecting"
    ANALYZING = "analyzing"
    DONE = "done"
    FAILED = "failed"


ACTIVE_STATUSES = (
    IncidentStatus.QUEUED,
    IncidentStatus.COLLECTING,
    IncidentStatus.ANALYZING,
)


class Mode(StrEnum):
    CLIENT_CONFIG = "MODE_CLIENT_CONFIG"
    DATABASE_LOGIC = "MODE_DATABASE_LOGIC"
    PERFORMANCE_CONCURRENCY = "MODE_PERFORMANCE_CONCURRENCY"


class Trigger(BaseModel):
    method: str
    route: str
    status_code: int | None
    duration_ms: float
    started_at: datetime


class LogEntry(BaseModel):
    time: datetime
    level: str
    logger: str
    message: str
    attributes: dict[str, str]
    traceback: str | None


class SpanNode(BaseModel):
    name: str
    kind: str
    offset_ms: float
    duration_ms: float
    error: str | None
    attributes: dict[str, str]
    children: list[SpanNode]


class ContextRequest(BaseModel):
    time: datetime
    trace_id: str
    method: str
    route: str
    status_code: int | None
    duration_ms: float


class CodeExcerpt(BaseModel):
    file: str
    function: str
    line: int
    code: str


class Evidence(BaseModel):
    trigger: Trigger
    error_logs: list[LogEntry]
    timeline: list[str]
    span_tree: list[SpanNode]
    context_requests: list[ContextRequest]
    code_excerpts: list[CodeExcerpt]


def _filled(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


Filled = Annotated[str, AfterValidator(_filled)]


def _one_line(value: str) -> str:
    value = value.strip()
    if "\n" in value or "\r" in value:
        raise ValueError("must be one line")
    return value


class ModelOutput(BaseModel):
    """A model's structured reply. Its JSON schema is the request's strict schema,
    so checks that the schema cannot carry live in validators.
    """

    model_config = ConfigDict(extra="forbid")


class Triage(ModelOutput):
    mode: Mode
    keywords: list[str]
    primary_error: Filled


class Location(ModelOutput):
    file: Filled
    function: Filled
    line: int


class Signature(ModelOutput):
    status_code: int
    error_fragment: Annotated[Filled, AfterValidator(_one_line)]

    @field_validator("status_code")
    @classmethod
    def _http_status(cls, value: int) -> int:
        if not 100 <= value <= 599:
            raise ValueError("not an HTTP status")
        return value

    @property
    def text(self) -> str:
        """The line a reproduction script prints when it sees the error."""
        return f"HTTP {self.status_code} {self.error_fragment}"


class Analysis(ModelOutput):
    category: Filled
    root_cause: Filled
    evidence: list[str]
    location: Location
    fix: Filled
    verification: list[str]
    expected_signature: Signature


class Script(ModelOutput):
    script: Filled

    @field_validator("script")
    @classmethod
    def _compiles(cls, script: str) -> str:
        try:
            compile(script, "repro.py", "exec")
        except SyntaxError as exc:
            raise ValueError(f"not Python: {exc.msg} (line {exc.lineno})") from None
        return script


class StartIncident(BaseModel):
    trace_id: TraceId


_NEXT = {
    IncidentStatus.QUEUED: IncidentStatus.COLLECTING,
    IncidentStatus.COLLECTING: IncidentStatus.ANALYZING,
    IncidentStatus.ANALYZING: IncidentStatus.DONE,
}
_STAGE = {
    IncidentStatus.QUEUED: "排隊",
    IncidentStatus.COLLECTING: "收集證據",
    IncidentStatus.ANALYZING: "分析",
}


def _now() -> datetime:
    return datetime.now(UTC)


class Incident(BaseModel):
    """One analysis. Each status carries exactly the fields that status needs."""

    id: UUID = Field(default_factory=uuid4)
    trace_id: TraceId
    status: IncidentStatus = IncidentStatus.QUEUED
    created_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    error: str | None = None
    evidence: Evidence | None = None
    triage: Triage | None = None
    analysis: Analysis | None = None
    script: str | None = None

    @model_validator(mode="after")
    def _fields_match_status(self) -> Self:
        if (self.finished_at is None) != (self.status in ACTIVE_STATUSES):
            raise ValueError("finished_at is set exactly when the analysis ended")
        if (self.error is not None) != (self.status is IncidentStatus.FAILED):
            raise ValueError("error is set exactly when the analysis failed")
        if self.status in (IncidentStatus.ANALYZING, IncidentStatus.DONE) and (
            self.evidence is None
        ):
            raise ValueError("analyzing and done need evidence")
        if self.status is IncidentStatus.DONE and None in (
            self.triage,
            self.analysis,
            self.script,
        ):
            raise ValueError("done needs triage, analysis and script")
        return self

    def advance(self, **fields: object) -> Incident:
        following = _NEXT[self.status]
        if following is IncidentStatus.DONE:
            fields["finished_at"] = _now()
        return Incident.model_validate({**dict(self), **fields, "status": following})

    def fail(self, error: str) -> Incident:
        return Incident.model_validate(
            {
                **dict(self),
                "status": IncidentStatus.FAILED,
                "finished_at": _now(),
                "error": f"{_STAGE[self.status]}失敗：{error}",
            }
        )
