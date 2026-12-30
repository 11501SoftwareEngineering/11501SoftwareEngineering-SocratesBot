"""Send each PR's checks to the local backend and compare the answers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from scripts.demo.registry import Check, PrDemo
from scripts.seed.catalog import SHARED_PASSWORD
from scripts.seed.errors import SeedError

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
API_PREFIX = "/api/v1"


@dataclass(frozen=True, slots=True)
class CheckResult:
    pr: int
    request: str
    problems: list[str]


def problems_of(check: Check, status: int, text: str) -> list[str]:
    """What differs from the expected answer; empty when the check passes."""
    found = []
    if status != check.status:
        found.append(f"狀態碼是 {status}，預期 {check.status}")
    found += [f"回應沒有「{part}」" for part in check.has if part not in text]
    found += [f"回應不應該有「{part}」" for part in check.lacks if part in text]
    return found


def _readable(response: httpx.Response) -> str:
    """JSON in one fixed form, so expected text does not depend on spacing."""
    try:
        return json.dumps(response.json(), ensure_ascii=False)
    except ValueError:
        return response.text


class DemoChecker:
    def __init__(self, client: httpx.Client, base_url: str) -> None:
        if urlsplit(base_url).hostname not in LOCAL_HOSTS:
            raise SeedError("demo-check 只能對本機的後端執行")
        self._client = client
        self._base = base_url.rstrip("/")
        self._tokens: dict[str, str] = {}

    def _token(self, account: str) -> str:
        if account not in self._tokens:
            response = self._client.post(
                f"{self._base}{API_PREFIX}/auth/login",
                json={"account_id": account, "password": SHARED_PASSWORD},
            )
            # Bearer only: a refresh cookie would sign in the "none" checks.
            self._client.cookies.clear()
            if response.status_code != 200:
                raise SeedError(f"{account} 無法登入（HTTP {response.status_code}）")
            self._tokens[account] = response.headers["Authorization"]
        return self._tokens[account]

    def _url(self, path: str) -> str:
        # The registry writes pages outside /api/v1 (docs, metrics) as full URLs.
        default = "http://localhost:8000"
        if path.startswith(default):
            return self._base + path.removeprefix(default)
        return f"{self._base}{API_PREFIX}{path}"

    def run(self, demo: PrDemo) -> list[CheckResult]:
        return [self._run_one(demo, check) for check in demo.checks]

    def _run_one(self, demo: PrDemo, check: Check) -> CheckResult:
        account = check.account or demo.account
        request = f"{check.method} {check.path}（{account or '不登入'}）"
        headers = {}
        if account not in (None, "none"):
            try:
                headers["Authorization"] = self._token(account)
            except SeedError as exc:
                return CheckResult(pr=demo.pr, request=request, problems=[str(exc)])
        body = check.body
        if check.long:
            body = {
                **(body or {}),
                **{field: "長" * size for field, size in check.long.items()},
            }
        for _ in range(check.repeat):
            response = self._client.request(
                check.method, self._url(check.path), json=body, headers=headers
            )
        self._client.cookies.clear()
        return CheckResult(
            pr=demo.pr,
            request=request,
            problems=problems_of(check, response.status_code, _readable(response)),
        )
