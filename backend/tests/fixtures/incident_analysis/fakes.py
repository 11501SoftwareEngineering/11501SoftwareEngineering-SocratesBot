"""Tempo, Loki and model stand-ins for incident analysis tests.

The JSON files are one real failed request from the dev stack:
POST /api/v1/auth/register with a NUL byte in the name.
"""

import json
from pathlib import Path

import httpx

TRACE_ID = "dfb8fb2f6fedfc7fe976e7fc04c35483"
_HERE = Path(__file__).parent

TRIAGE = {
    "mode": "MODE_DATABASE_LOGIC",
    "keywords": ["DBAPIError", "0x00"],
    "primary_error": 'invalid byte sequence for encoding "UTF8": 0x00',
}
ANALYSIS = {
    "category": "資料限制",
    "root_cause": "註冊時 name 含有 NUL 字元，PostgreSQL 拒絕寫入，例外未被處理而回 500。",
    "evidence": ['invalid byte sequence for encoding "UTF8": 0x00'],
    "location": {"file": "app/crud/user.py", "function": "create_user", "line": 156},
    "fix": "在 RegisterRequest 拒絕含 NUL 的字串並回 422。",
    "verification": ["送出含 NUL 的 name，應得到 422。"],
    "expected_signature": {
        "status_code": 500,
        "error_fragment": "Internal Server Error",
    },
}
SCRIPT = {"script": "print('HTTP 500 Internal Server Error')\n"}
REPLIES = {
    "incident_triage": TRIAGE,
    "incident_expert_database_logic": ANALYSIS,
    "incident_script": SCRIPT,
}


def fixture(name: str) -> dict:
    return json.loads((_HERE / f"{name}.json").read_text(encoding="utf-8"))


def tempo_and_loki(seen: list[httpx.Request] | None = None) -> httpx.MockTransport:
    def respond(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.path == f"/api/traces/{TRACE_ID}":
            return httpx.Response(200, json=fixture("trace"))
        if request.url.path == "/api/search":
            return httpx.Response(200, json=fixture("search"))
        if request.url.path == "/loki/api/v1/query_range":
            return httpx.Response(200, json=fixture("loki"))
        return httpx.Response(404)

    return httpx.MockTransport(respond)


def model_endpoint(
    replies: dict[str, dict], seen: list[dict] | None = None
) -> httpx.MockTransport:
    """Chat completions that answer by the request's schema name."""

    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if seen is not None:
            seen.append(payload)
        name = payload["response_format"]["json_schema"]["name"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(replies[name])},
                    }
                ]
            },
        )

    return httpx.MockTransport(respond)
