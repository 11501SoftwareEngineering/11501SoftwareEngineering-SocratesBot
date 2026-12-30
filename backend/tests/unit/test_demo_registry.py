"""Unit tests for the PR showcase: registry, guide, and checker."""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace

import httpx
import pytest

from app.models.topic import Topic
from app.services.opening_translation import translated_opening
from app.services.report_translation import text_slots, translated_report
from scripts.demo.check import DemoChecker, problems_of
from scripts.demo.guide import GUIDE_PATH, demo_lines, render_guide
from scripts.demo.registry import Check, PrDemo, load_registry
from scripts.demo.replay import REPLAYS, replay
from scripts.seed import demo_catalog as c
from scripts.seed.catalog import CORE_ACCOUNTS, DEFAULT_PACKS
from scripts.seed.errors import SeedError
from scripts.seed.packs.demo import opening_cache_key, report_cache_key
from scripts.seed.runner import resolve_packs

ACCOUNTS = {row.account_id for row in (*CORE_ACCOUNTS, *c.DEMO_ACCOUNTS)}


def test_each_pr_is_listed_once() -> None:
    registry = load_registry()
    numbers = [demo.pr for demo in registry.prs]

    assert numbers == sorted(set(numbers))
    assert not set(numbers) & set(registry.dependabot)


def test_registry_uses_known_accounts_and_placeholders() -> None:
    for demo in load_registry().prs:
        used = {demo.account, *(check.account for check in demo.checks)}
        assert used <= ACCOUNTS | {None, "none"}, demo.pr
        texts = [demo.steps or "", demo.page or "", *(k.path for k in demo.checks)]
        assert not re.search(r"\{\w+\}", " ".join(texts)), demo.pr


def test_guide_is_up_to_date() -> None:
    assert GUIDE_PATH.read_text(encoding="utf-8") == render_guide(load_registry()), (
        "run make -C backend demo-docs"
    )


def test_demo_needs_steps_or_a_reason() -> None:
    with pytest.raises(ValueError, match="either steps or none"):
        PrDemo(pr=1, title="t")
    with pytest.raises(ValueError, match="either steps or none"):
        PrDemo(pr=1, title="t", steps="s", none="n")
    assert "沒有可以展示的功能：n" in demo_lines(PrDemo(pr=1, title="t", none="n"))


def test_check_needs_one_request() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        Check(get="/a", post="/b", status=200)


def test_problems_compare_status_and_text() -> None:
    check = Check(get="/a", status=200, has=["甲"], lacks=["乙"])

    assert problems_of(check, 200, "甲") == []
    assert len(problems_of(check, 404, "乙")) == 3


def test_checker_refuses_a_remote_backend() -> None:
    with httpx.Client() as client, pytest.raises(Exception, match="本機"):
        DemoChecker(client, "https://example.com")


def test_checker_signs_in_and_reports_a_failed_login() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/login":
            if b"demo-s02" in request.content:
                return httpx.Response(401)
            return httpx.Response(200, headers={"Authorization": "Bearer x"})
        assert request.headers["Authorization"] == "Bearer x"
        return httpx.Response(200, json={"name": "王小明"})

    demo = PrDemo(
        pr=1,
        title="t",
        steps="s",
        account="demo-s01",
        checks=[
            Check(get="/me", status=200, has=['"name": "王小明"']),
            Check.model_validate({"get": "/me", "as": "demo-s02", "status": 200}),
        ],
    )
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        passed, failed = DemoChecker(client, "http://localhost:8000").run(demo)

    assert passed.problems == []
    assert failed.problems == ["demo-s02 無法登入（HTTP 401）"]


def test_demo_pack_is_opt_in_and_runs_last() -> None:
    assert "demo" not in DEFAULT_PACKS
    assert resolve_packs("demo,course_graph,auth") == ("auth", "course_graph", "demo")


@pytest.mark.parametrize("language", ["en", "es"])
def test_seeded_opening_translation_is_found_without_ai(language: str) -> None:
    topic = Topic(
        opening_message="你好", content_language="zh-TW", model_id="openai/gpt-6-luna"
    )
    key = opening_cache_key(topic, language)
    session = SimpleNamespace(generation_meta={key: "Hello"})

    text = asyncio.run(translated_opening(None, session, topic, "你好", language))

    assert text == "Hello"


@pytest.mark.parametrize("language", sorted(c.TRANSLATIONS))
def test_every_translated_text_has_each_language(language: str) -> None:
    assert c.TRANSLATIONS[language].keys() == c.ENGLISH.keys()


@pytest.mark.parametrize("language", ["en", "es"])
def test_seeded_report_translation_is_found_without_ai(language: str) -> None:
    body = {"viewpoint_summary": "我覺得不行"}
    source = {
        "model_id": "openai/gpt-6-luna",
        "material": {"interfaceLanguage": "zh-TW"},
    }
    texts = {f"s{index}": "No" for index in range(len(text_slots(body)))}
    attempt = SimpleNamespace(
        generation_meta={
            "report_source": source,
            report_cache_key(body, source, language): texts,
        }
    )

    result = asyncio.run(translated_report(None, attempt, None, body, language))

    assert texts
    assert result == {"viewpoint_summary": "No"}


def test_steps_mention_every_replay() -> None:
    mentioned = {
        int(number)
        for demo in load_registry().prs
        for number in re.findall(r"demo-replay PR=(\d+)", demo.steps or "")
    }
    assert mentioned == set(REPLAYS)


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (250, ["放得下，整段對話原文送出", "整理成摘要"]),
        (254, ["檢視挑戰：第 3 回合"]),
        (255, ["報告保存的進度：\n  立場：第 1 回合"]),
        (275, ["這次要寫 2400\n", "導魷："]),
        (278, ["使用 demo-key-b：HTTP 402\n  使用 demo-key-c：HTTP 200"]),
        (283, ["導魷：", "回應挑戰：尚未完成"]),
        (298, ["失敗（output_truncated）", "導魷："]),
        (303, ["是什麼讓你覺得不行", "請先針對目前的問題回答"]),
        (323, ["回覆語言：zh-TW", "回覆語言：en", "回覆語言：es"]),
        (353, ["被截斷", "上限 6750 tokens", "導魷："]),
        (355, ["畫面：正在分析", "畫面：正在想下一個問題\n", "收到一段："]),
        (420, ["西班牙文：No hay evidencia"]),
    ],
)
def test_replay_shows_the_behaviour(
    number: int, expected: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    asyncio.run(replay(number))

    output = capsys.readouterr().out
    assert [text for text in expected if text not in output] == []


def test_replay_of_another_pr_lists_the_available_ones() -> None:
    with pytest.raises(SeedError, match="PR 337 沒有對話重播"):
        asyncio.run(replay(337))
