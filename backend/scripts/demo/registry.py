"""Load ``prs.yaml``: how to show each merged PR."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from scripts.seed import demo_catalog as c

PRS_PATH = Path(__file__).with_name("prs.yaml")
REPOSITORY = (
    "https://github.com/11501SoftwareEngineering/11501SoftwareEngineering-SocratesBot"
)

PLACEHOLDERS: dict[str, str] = {
    "course": str(c.COURSE_ID),
    "nokey_course": str(c.NO_SETUP_COURSE_ID),
    "code": c.COURSE_CODE,
    "setup": str(c.SETUP_TOPIC_ID),
    "open": str(c.OPEN_TOPIC_ID),
    "draft": str(c.DRAFT_TOPIC_ID),
    "published": str(c.PUBLISHED_TOPIC_ID),
    "s_progress": str(c.SESSION_IN_PROGRESS),
    "s_consent": str(c.SESSION_CONSENT),
    "s_last": str(c.SESSION_LAST_TURN),
    "s_en": str(c.SESSION_ENGLISH_OPEN),
    "r_done": str(c.SESSION_COMPLETED),
    "r_en": str(c.SESSION_ENGLISH_REPORT),
    "r_limit": str(c.SESSION_TURN_LIMIT),
    "r_none": str(c.SESSION_NO_ANSWER),
    "e_server": str(c.EVENT_SERVER),
    "e_own": str(c.EVENT_OWN_KEY),
    "e_expired": str(c.EVENT_EXPIRED),
}


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Check(_Entry):
    """One API request whose answer shows the PR's behaviour."""

    get: str | None = None
    post: str | None = None
    put: str | None = None
    patch: str | None = None
    account: str | None = Field(default=None, alias="as")
    body: dict[str, Any] | None = None
    long: dict[str, int] = Field(default_factory=dict)
    repeat: int = Field(default=1, ge=1)
    status: int
    has: list[str] = Field(default_factory=list)
    lacks: list[str] = Field(default_factory=list)

    @property
    def _paths(self) -> dict[str, str]:
        rows = {
            "GET": self.get,
            "POST": self.post,
            "PUT": self.put,
            "PATCH": self.patch,
        }
        return {method: path for method, path in rows.items() if path is not None}

    @model_validator(mode="after")
    def one_request(self) -> Self:
        if len(self._paths) != 1:
            raise ValueError("a check needs exactly one of get, post, put, patch")
        return self

    @property
    def method(self) -> str:
        return next(iter(self._paths))

    @property
    def path(self) -> str:
        return self._paths[self.method]


class PrDemo(_Entry):
    pr: int
    title: str
    none: str | None = None
    account: str | None = None
    page: str | None = None
    needs: list[Literal["ai", "system_ai", "monitoring"]] = Field(default_factory=list)
    steps: str | None = None
    checks: list[Check] = Field(default_factory=list)

    @model_validator(mode="after")
    def steps_or_reason(self) -> Self:
        if (self.none is None) == (self.steps is None):
            raise ValueError(f"PR {self.pr}: write either steps or none")
        return self

    @property
    def url(self) -> str:
        return f"{REPOSITORY}/pull/{self.pr}"


class Registry(_Entry):
    prs: list[PrDemo]
    dependabot: dict[int, str]


def _fill(value: Any) -> Any:
    """Replace ``{name}`` in every string; an unknown name stays visible."""
    if isinstance(value, str):
        for name, text in PLACEHOLDERS.items():
            value = value.replace("{" + name + "}", text)
        return value
    if isinstance(value, list):
        return [_fill(item) for item in value]
    if isinstance(value, dict):
        return {key: _fill(item) for key, item in value.items()}
    return value


@lru_cache
def load_registry() -> Registry:
    raw = yaml.safe_load(PRS_PATH.read_text(encoding="utf-8"))
    return Registry.model_validate(_fill(raw))
