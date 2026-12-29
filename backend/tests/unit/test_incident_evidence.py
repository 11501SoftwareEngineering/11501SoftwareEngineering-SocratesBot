from datetime import UTC, datetime

import httpx
import pytest

from app.schemas.incident_analysis import LogEntry
from app.services import incident_evidence
from app.services.incident_evidence import SOURCE_DIR, EvidenceError, Span, collect
from tests.fixtures.incident_analysis.fakes import TRACE_ID, fixture, tempo_and_loki

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_evidence_from_a_real_failed_request() -> None:
    seen: list[httpx.Request] = []

    evidence = await collect(TRACE_ID, transport=tempo_and_loki(seen))

    trigger = evidence.trigger
    assert (trigger.method, trigger.route, trigger.status_code) == (
        "POST",
        "/api/v1/auth/register",
        500,
    )
    assert [log.message for log in evidence.error_logs] == [
        "unhandled DBAPIError on POST /api/v1/auth/register"
    ]
    assert [(r.method, r.route, r.status_code) for r in evidence.context_requests] == [
        ("POST", "/api/v1/auth/login", 200),
        ("GET", "/api/v1/users/me", 401),
    ]
    assert evidence.span_tree[0].name == "POST /api/v1/auth/register"
    assert any(
        "invalid byte sequence" in (child.error or "")
        for child in evidence.span_tree[0].children
    )
    assert evidence.timeline[0].startswith("+0.0ms SPAN POST /api/v1/auth/register")
    assert (
        evidence.timeline[-1].startswith("+")
        and "LOG ERROR app.main" in (evidence.timeline[-1])
    )

    loki = next(r for r in seen if r.url.path == "/loki/api/v1/query_range")
    assert loki.url.params["query"] == (
        f'{{service_name="squicrates-backend"}} | trace_id="{TRACE_ID}"'
    )


async def test_tracebacks_keep_only_our_frames_with_their_source() -> None:
    evidence = await collect(TRACE_ID, transport=tempo_and_loki([]))

    traceback = evidence.error_logs[0].traceback or ""
    assert "site-packages" not in traceback
    assert 'File "app/crud/user.py", line 156, in create_user' in traceback
    assert "sqlalchemy.exc.DBAPIError" in traceback
    assert [(c.file, c.function, c.line) for c in evidence.code_excerpts][-3:] == [
        ("app/api/v1/routes/auth.py", "register", 48),
        ("app/services/auth.py", "register_user", 72),
        ("app/crud/user.py", "create_user", 156),
    ]
    source = (SOURCE_DIR / "crud" / "user.py").read_text(encoding="utf-8")
    failing_line = source.splitlines()[155]
    assert f">  156  {failing_line}" in evidence.code_excerpts[-1].code


async def test_no_url_user_agent_or_client_address_leaves_the_backend() -> None:
    evidence = await collect(TRACE_ID, transport=tempo_and_loki([]))

    sent = evidence.model_dump_json()
    for field in ("http.url", "http.user_agent", "net.peer.ip", "http.target"):
        assert field not in sent
    assert "curl/" not in sent


async def test_a_trace_tempo_does_not_have_fails_with_a_reason() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(404))

    with pytest.raises(EvidenceError, match="Tempo 找不到這個 trace"):
        await collect(TRACE_ID, transport=transport)


def _answered_200(*, root_status: dict) -> httpx.MockTransport:
    """The fixture request, but its server span says 200; a child span still failed."""
    trace = fixture("trace")
    [root] = [
        span
        for batch in trace["batches"]
        for scope in batch["scopeSpans"]
        for span in scope["spans"]
        if span["kind"] == "SPAN_KIND_SERVER"
    ]
    root["status"] = root_status
    for attribute in root["attributes"]:
        if attribute["key"] == "http.status_code":
            attribute["value"] = {"intValue": "200"}
    others = tempo_and_loki()

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/traces/{TRACE_ID}":
            return httpx.Response(200, json=trace)
        return others.handler(request)

    return httpx.MockTransport(respond)


async def test_a_request_that_succeeded_is_not_analyzed() -> None:
    with pytest.raises(EvidenceError, match="這個請求沒有失敗（HTTP 200）"):
        await collect(TRACE_ID, transport=_answered_200(root_status={}))


async def test_a_stream_that_failed_after_its_200_is_analyzed() -> None:
    failed = {"code": "STATUS_CODE_ERROR"}

    evidence = await collect(TRACE_ID, transport=_answered_200(root_status=failed))

    assert evidence.trigger.status_code == 200
    assert evidence.span_tree[0].error


def _search_hit(trace_id: str) -> dict:
    return {
        "traceID": trace_id,
        "rootTraceName": "GET",
        "startTimeUnixNano": "1797056206019478000",
        "durationMs": 2,
        "spanSet": {
            "spans": [
                {
                    "attributes": [
                        {"key": "http.method", "value": {"stringValue": "GET"}},
                        {"key": "http.route", "value": {"stringValue": "nil"}},
                        {"key": "http.status_code", "value": {"intValue": "404"}},
                    ]
                }
            ]
        },
    }


def test_a_request_without_a_route_is_named_so() -> None:
    [request] = incident_evidence.parse_context(
        {"traces": [_search_hit("0" * 32)]}, trace_id=TRACE_ID
    )

    assert (request.method, request.route, request.status_code) == (
        "GET",
        "(no route)",
        404,
    )


def test_frames_from_any_checkout_map_to_our_source() -> None:
    for path in (
        "/app/app/services/auth.py",
        "/home/someone/repo/backend/app/services/auth.py",
    ):
        assert incident_evidence.our_file(path, SOURCE_DIR) == (
            "app/services/auth.py",
            SOURCE_DIR / "services" / "auth.py",
        )
    assert (
        incident_evidence.our_file(
            "/app/.venv/lib/python3.13/site-packages/app/services/auth.py", SOURCE_DIR
        )
        is None
    )


def test_traceback_paths_cannot_reach_other_files(tmp_path) -> None:
    source = tmp_path / "app"
    source.mkdir()
    (source / "ours.py").write_text("ours")
    (source / "data.json").write_text("{}")
    (tmp_path / ".env").write_text("SECRET=1")
    (tmp_path / "outside.py").write_text("outside")
    (source / "link.py").symlink_to(tmp_path / ".env")

    assert incident_evidence.our_file("/x/app/ours.py", source) is not None
    for path in (
        "/x/app/../.env",
        "/x/app/../outside.py",
        "/x/app/data.json",
        "/x/app/link.py",
    ):
        assert incident_evidence.our_file(path, source) is None, path


def test_search_ids_without_their_leading_zeros_still_match() -> None:
    analyzed, other = "0" + "a" * 31, "00" + "b" * 30
    found = [_search_hit(analyzed.lstrip("0")), _search_hit(other.lstrip("0"))]

    [request] = incident_evidence.parse_context({"traces": found}, trace_id=analyzed)

    assert request.trace_id == other


def test_a_long_request_is_cut_down_around_its_error() -> None:
    def span(number: int, parent: int | None, error: str | None = None) -> Span:
        return Span(
            id=f"{number:016x}",
            parent_id=None if parent is None else f"{parent:016x}",
            name=f"span {number}",
            kind="server" if parent is None else "internal",
            start_ns=number * 1000,
            end_ns=number * 1000 + 500,
            error=error,
            attributes={},
            stacktraces=(),
        )

    def log(number: int, level: str) -> LogEntry:
        return LogEntry(
            time=datetime.fromtimestamp(number, UTC),
            level=level,
            logger="app",
            message=f"log {number}",
            attributes={},
            traceback=None,
        )

    spans = [span(0, None), *(span(n, 0) for n in range(1, 300)), span(300, 299)]
    spans.append(span(301, 300, error="RuntimeError"))
    logs = [log(n, "info") for n in range(299)] + [log(299, "error")]

    evidence = incident_evidence.build_evidence(spans, logs, [], [], SOURCE_DIR)

    def names(nodes) -> list[str]:
        return [n for node in nodes for n in (node.name, *names(node.children))]

    kept = names(evidence.span_tree)
    assert len(kept) == 100
    assert {"span 0", "span 299", "span 300", "span 301"} <= set(kept)
    assert [entry.message for entry in evidence.error_logs] == ["log 299"]
    assert evidence.timeline[-1] == "OMITTED 202 spans and 200 log lines"
    assert len(evidence.timeline) == 100 + 100 + 1
