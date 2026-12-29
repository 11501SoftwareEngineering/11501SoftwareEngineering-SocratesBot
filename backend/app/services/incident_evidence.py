"""Evidence for one failed request from Tempo, Loki and our source.

Only listed span attributes go on: no URL, user agent or client address reaches a model.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import httpx

from app.core.config import BACKEND_DIR, settings
from app.core.telemetry import SERVICE_NAME
from app.schemas.incident_analysis import (
    CodeExcerpt,
    ContextRequest,
    Evidence,
    LogEntry,
    SpanNode,
    Trigger,
)

SOURCE_DIR = BACKEND_DIR / "app"
_TIMEOUT_S = 15.0
_WINDOW_NS = 60 * 10**9
_CONTEXT_BEFORE_S = 60
_MAX_VALUE_CHARS = 500
_MAX_EXCERPTS = 8
_MAX_SPANS = 100
_MAX_LOGS = 100
_SPAN_ATTRIBUTES = frozenset(
    {
        "http.method",
        "http.route",
        "http.status_code",
        "db.system",
        "db.operation",
        "db.statement",
        "error.type",
    }
)
_SPAN_ATTRIBUTE_PREFIXES = ("gen_ai.", "squicrates.")
# Loki stream labels and OTLP fields that say nothing about the failure.
_LOG_NOISE = frozenset(
    {
        "deployment_environment_name",
        "detected_level",
        "exception_stacktrace",
        "flags",
        "observed_timestamp",
        "scope_name",
        "service_instance_id",
        "service_name",
        "severity_number",
        "severity_text",
        "span_id",
        "telemetry_sdk_language",
        "telemetry_sdk_name",
        "telemetry_sdk_version",
        "trace_id",
    }
)
_PROBLEM_LEVELS = frozenset({"warn", "warning", "error", "fatal", "critical"})
_FRAME = re.compile(
    r'^  File "(?P<path>[^"]+)", line (?P<line>\d+), in (?P<function>.+)$'
)
_CONTEXT_QUERY = (
    f'{{ resource.service.name = "{SERVICE_NAME}" && kind = server }}'
    " | select(span.http.method, span.http.route, span.http.status_code)"
)


class EvidenceError(Exception):
    """Evidence could not be collected. The message is shown to the admin."""


@dataclass(frozen=True)
class Span:
    id: str
    parent_id: str | None
    name: str
    kind: str
    start_ns: int
    end_ns: int
    error: str | None
    attributes: dict[str, str]
    stacktraces: tuple[str, ...]


@dataclass(frozen=True)
class Frame:
    file: str
    path: Path
    line: int
    function: str


def _hex(span_id: str) -> str:
    """Tempo's JSON carries span ids in base64."""
    return base64.b64decode(span_id).hex()


def _value(value: dict) -> str:
    for kind in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if kind in value:
            return str(value[kind])
    if "arrayValue" in value:
        return ", ".join(_value(item) for item in value["arrayValue"].get("values", []))
    return ""


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_VALUE_CHARS else text[:_MAX_VALUE_CHARS] + "…"


def _kept(key: str) -> bool:
    return key in _SPAN_ATTRIBUTES or key.startswith(_SPAN_ATTRIBUTE_PREFIXES)


def parse_spans(trace: dict) -> list[Span]:
    spans = []
    for batch in trace.get("batches", []):
        for scope in batch.get("scopeSpans", []):
            for raw in scope.get("spans", []):
                attributes = {
                    a["key"]: _value(a["value"]) for a in raw.get("attributes", [])
                }
                exceptions = [
                    {a["key"]: _value(a["value"]) for a in event.get("attributes", [])}
                    for event in raw.get("events", [])
                    if event.get("name") == "exception"
                ]
                status = raw.get("status", {})
                error = None
                if status.get("code") == "STATUS_CODE_ERROR":
                    error = status.get("message") or next(
                        (
                            e["exception.type"]
                            for e in exceptions
                            if "exception.type" in e
                        ),
                        "error",
                    )
                spans.append(
                    Span(
                        id=_hex(raw["spanId"]),
                        parent_id=_hex(raw["parentSpanId"])
                        if raw.get("parentSpanId")
                        else None,
                        name=raw["name"],
                        kind=raw.get("kind", "").removeprefix("SPAN_KIND_").lower(),
                        start_ns=int(raw["startTimeUnixNano"]),
                        end_ns=int(raw["endTimeUnixNano"]),
                        error=_clip(error) if error else None,
                        attributes={
                            k: _clip(v) for k, v in attributes.items() if _kept(k)
                        },
                        stacktraces=tuple(
                            e["exception.stacktrace"]
                            for e in exceptions
                            if e.get("exception.stacktrace")
                        ),
                    )
                )
    if not spans:
        raise EvidenceError("Tempo 回傳的 trace 沒有任何 span")
    return spans


def root_span(spans: list[Span]) -> Span:
    ids = {span.id for span in spans}
    roots = [s for s in spans if s.kind == "server" and s.parent_id not in ids]
    if not roots:
        raise EvidenceError("這個 trace 沒有 HTTP 請求的 server span")
    return min(roots, key=lambda span: span.start_ns)


def _time(ns: int) -> datetime:
    return datetime.fromtimestamp(ns / 1e9, UTC)


def our_file(path: str, source_dir: Path) -> tuple[str, Path] | None:
    """Map a traceback path from any checkout or container to our source tree.

    The path comes from log text, so it must not lead to any other file.
    """
    if "site-packages" in path or not path.endswith(".py"):
        return None
    root = source_dir.resolve()
    parts = PurePosixPath(path).parts
    for index in reversed(range(len(parts))):
        rest = parts[index + 1 :]
        if parts[index] == "app" and rest:
            candidate = source_dir.joinpath(*rest)
            if candidate.is_file() and candidate.resolve().is_relative_to(root):
                return "/".join(("app", *rest)), candidate
    return None


def compact_traceback(text: str, source_dir: Path) -> tuple[str, list[Frame]]:
    """Keep our frames and every exception line; count library frames."""
    out: list[str] = []
    frames: list[Frame] = []
    skipped = 0
    code_follows = False

    def flush() -> None:
        nonlocal skipped
        if skipped:
            out.append(f"  ... {skipped} library frames")
            skipped = 0

    for line in text.splitlines():
        if match := _FRAME.match(line):
            ours = our_file(match["path"], source_dir)
            code_follows = ours is not None
            if ours is None:
                skipped += 1
                continue
            flush()
            out.append(
                f'  File "{ours[0]}", line {match["line"]}, in {match["function"]}'
            )
            frames.append(
                Frame(ours[0], ours[1], int(match["line"]), match["function"])
            )
        elif line.startswith("    "):
            if code_follows and line.strip(" ^~"):
                out.append(line)
            code_follows = False
        elif line.strip():
            flush()
            out.append(line)
    flush()
    return "\n".join(out), frames


def parse_logs(loki: dict, source_dir: Path) -> tuple[list[LogEntry], list[Frame]]:
    entries: list[tuple[int, LogEntry]] = []
    frames: list[Frame] = []
    for stream in loki.get("data", {}).get("result", []):
        for value in stream.get("values", []):
            fields = {
                **stream.get("stream", {}),
                **(value[2] if len(value) > 2 else {}),
            }
            traceback = None
            if stacktrace := fields.get("exception_stacktrace"):
                traceback, found = compact_traceback(stacktrace, source_dir)
                frames += found
            level = fields.get("detected_level") or fields.get("severity_text", "")
            entries.append(
                (
                    int(value[0]),
                    LogEntry(
                        time=_time(int(value[0])),
                        level=level.lower(),
                        logger=fields.get("scope_name", ""),
                        message=_clip(value[1]),
                        attributes={
                            k: _clip(str(v))
                            for k, v in fields.items()
                            if k not in _LOG_NOISE
                        },
                        traceback=traceback,
                    ),
                )
            )
    entries.sort(key=lambda pair: pair[0])
    return [entry for _, entry in entries], frames


def parse_context(search: dict, *, trace_id: str) -> list[ContextRequest]:
    requests = []
    for found in search.get("traces", []):
        # Tempo's search drops the leading zeros of a trace id.
        found_id = found["traceID"].zfill(32)
        if found_id == trace_id:
            continue
        spans = found.get("spanSet", {}).get("spans", [])
        # select() reports an attribute the span lacks as the string "nil".
        attributes = {
            a["key"]: value
            for span in spans[:1]
            for a in span["attributes"]
            if (value := _value(a["value"])) != "nil"
        }
        status = attributes.get("http.status_code")
        requests.append(
            ContextRequest(
                time=_time(int(found["startTimeUnixNano"])),
                trace_id=found_id,
                method=attributes.get("http.method", ""),
                route=attributes.get("http.route", "(no route)"),
                status_code=int(status) if status else None,
                duration_ms=float(found.get("durationMs", 0)),
            )
        )
    return sorted(requests, key=lambda request: request.time)


def _excerpt(frame: Frame) -> CodeExcerpt:
    lines = frame.path.read_text(encoding="utf-8").splitlines()
    first, last = max(1, frame.line - 6), min(len(lines), frame.line + 3)
    code = "\n".join(
        f"{'>' if number == frame.line else ' '}{number:5d}  {lines[number - 1]}"
        for number in range(first, last + 1)
    )
    return CodeExcerpt(
        file=frame.file, function=frame.function, line=frame.line, code=code
    )


def _tree(
    span: Span, children: dict[str | None, list[Span]], start_ns: int
) -> SpanNode:
    return SpanNode(
        name=span.name,
        kind=span.kind,
        offset_ms=round((span.start_ns - start_ns) / 1e6, 2),
        duration_ms=round((span.end_ns - span.start_ns) / 1e6, 2),
        error=span.error,
        attributes=span.attributes,
        children=[
            _tree(child, children, start_ns)
            for child in sorted(children.get(span.id, []), key=lambda s: s.start_ns)
        ],
    )


def bounded_spans(spans: list[Span]) -> list[Span]:
    by_id = {span.id: span for span in spans}
    ordered = sorted(spans, key=lambda span: span.start_ns)
    keep: set[str] = set()
    for span in [s for s in ordered if s.error] + ordered:
        chain: list[str] = []
        node: Span | None = span
        while node is not None and node.id not in keep and node.id not in chain:
            chain.append(node.id)
            node = by_id.get(node.parent_id or "")
        if len(keep) + len(chain) <= _MAX_SPANS:
            keep.update(chain)
    return [span for span in spans if span.id in keep]


def bounded_logs(logs: list[LogEntry]) -> list[LogEntry]:
    ranked = sorted(
        range(len(logs)), key=lambda i: logs[i].level not in _PROBLEM_LEVELS
    )
    keep = set(ranked[:_MAX_LOGS])
    return [entry for i, entry in enumerate(logs) if i in keep]


def build_evidence(
    spans: list[Span],
    logs: list[LogEntry],
    log_frames: list[Frame],
    context: list[ContextRequest],
    source_dir: Path,
) -> Evidence:
    root = root_span(spans)
    status = root.attributes.get("http.status_code")
    trigger = Trigger(
        method=root.attributes.get("http.method", ""),
        route=root.attributes.get("http.route", root.name),
        status_code=int(status) if status else None,
        duration_ms=round((root.end_ns - root.start_ns) / 1e6, 2),
        started_at=_time(root.start_ns),
    )
    kept_spans, kept_logs = bounded_spans(spans), bounded_logs(logs)
    ids = {span.id for span in kept_spans}
    children: dict[str | None, list[Span]] = {}
    for span in kept_spans:
        children.setdefault(
            span.parent_id if span.parent_id in ids else None, []
        ).append(span)

    def offset(ns: int) -> str:
        return f"+{(ns - root.start_ns) / 1e6:.1f}ms"

    timeline = [
        (
            span.start_ns,
            f"{offset(span.start_ns)} SPAN {span.name} ({span.kind}, "
            f"{(span.end_ns - span.start_ns) / 1e6:.1f}ms)"
            + (f" ERROR {span.error}" if span.error else ""),
        )
        for span in kept_spans
    ]
    timeline += [
        (
            int(entry.time.timestamp() * 1e9),
            f"{offset(int(entry.time.timestamp() * 1e9))} LOG {entry.level.upper()} "
            f"{entry.logger}: {entry.message}",
        )
        for entry in kept_logs
    ]
    omitted = (len(spans) - len(kept_spans), len(logs) - len(kept_logs))
    note = (
        [f"OMITTED {omitted[0]} spans and {omitted[1]} log lines"]
        if any(omitted)
        else []
    )

    frames = log_frames or [
        frame
        for span in spans
        for stacktrace in span.stacktraces
        for frame in compact_traceback(stacktrace, source_dir)[1]
    ]
    unique = list({(f.file, f.line): f for f in frames}.values())
    return Evidence(
        trigger=trigger,
        error_logs=[entry for entry in kept_logs if entry.level in _PROBLEM_LEVELS],
        timeline=[line for _, line in sorted(timeline, key=lambda pair: pair[0])]
        + note,
        span_tree=[
            _tree(span, children, root.start_ns)
            for span in sorted(children.get(None, []), key=lambda s: s.start_ns)
        ],
        context_requests=context,
        code_excerpts=[_excerpt(frame) for frame in unique[-_MAX_EXCERPTS:]],
    )


async def collect(
    trace_id: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    source_dir: Path = SOURCE_DIR,
) -> Evidence:
    tempo = settings.INCIDENT_ANALYSIS_TEMPO_URL.rstrip("/")
    loki = settings.INCIDENT_ANALYSIS_LOKI_URL.rstrip("/")
    async with httpx.AsyncClient(transport=transport, timeout=_TIMEOUT_S) as http:
        response = await http.get(f"{tempo}/api/traces/{trace_id}")
        if response.status_code == 404:
            raise EvidenceError(
                "Tempo 找不到這個 trace：可能還沒寫入，或已超過保存期限"
            )
        response.raise_for_status()
        spans = parse_spans(response.json())
        root = root_span(spans)
        status = root.attributes.get("http.status_code")
        # A stream that fails after its 200 is marked on the span instead.
        if status and int(status) < 400 and root.error is None:
            raise EvidenceError(
                f"這個請求沒有失敗（HTTP {status}），只有失敗的請求能產生事件報告"
            )
        start_ns = min(span.start_ns for span in spans)
        end_ns = max(span.end_ns for span in spans)
        logs = await http.get(
            f"{loki}/loki/api/v1/query_range",
            params={
                "query": f'{{service_name="{SERVICE_NAME}"}} | trace_id="{trace_id}"',
                "start": start_ns - _WINDOW_NS,
                "end": end_ns + _WINDOW_NS,
                "limit": 500,
                "direction": "forward",
            },
        )
        logs.raise_for_status()
        search = await http.get(
            f"{tempo}/api/search",
            params={
                "q": _CONTEXT_QUERY,
                "start": start_ns // 10**9 - _CONTEXT_BEFORE_S,
                "end": end_ns // 10**9 + 1,
                "limit": 20,
                "spss": 1,
            },
        )
        search.raise_for_status()
    entries, frames = parse_logs(logs.json(), source_dir)
    return build_evidence(
        spans,
        entries,
        frames,
        parse_context(search.json(), trace_id=trace_id),
        source_dir,
    )
