"""Replay dialogue PRs in the terminal, without an API key or a database.

The model's answers are scripted; everything else is the backend's own dialogue
code. A scripted answer longer than the request's token limit is cut off, as a
real provider would do.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx

from app.core.config import settings
from app.core.prompts import PromptStage, prompt_for
from app.models.message import DialogueMessage
from app.models.topic import Topic
from app.services import model_client
from app.services.ai_usage import SYSTEM_KEY
from app.services.central_synthesis import no_evidence_output
from app.services.dialogue_context import (
    DialogueContextCheckpoint,
    DialogueContextPrompts,
    build_bounded_context,
)
from app.services.dialogue_progress import MILESTONES, validate_progress
from app.services.dialogue_turn import (
    TurnPrompts,
    TurnResult,
    catch_up_progress,
    dialogue_record,
    question_before,
    run_turn,
)
from app.services.key_pool import KeyPool
from app.services.model_client import ModelCallError, OpenAIChatClient
from app.services.report_adapter import source_snapshot
from scripts.seed import demo_catalog as c
from scripts.seed.errors import SeedError
from scripts.seed.packs.demo import exchanges_of, progress_of

ARGUMENT = c.ESSAY_TEACHER_DECIDES
MILESTONE_NAMES = dict(
    zip(MILESTONES, ("立場", "理由", "檢視挑戰", "回應挑戰"), strict=True)
)
VALID = {"thinkingProgress": "", "validity": "valid"}
CHALLENGE = {"method": "present_counterexample", "content": ARGUMENT.tutor_challenge}


@dataclass(frozen=True)
class Answer:
    """One scripted model answer, and how many tokens it takes to write."""

    content: dict[str, Any]
    tokens: int = 200


class ScriptedModel:
    """Answers the real client's HTTP requests, by task, in order."""

    def __init__(self, **answers: Answer | list[Answer]) -> None:
        self._answers = {
            task: list(rows) if isinstance(rows, list) else [rows]
            for task, rows in answers.items()
        }
        self.materials: dict[str, Any] = {}
        self.client = OpenAIChatClient(httpx.MockTransport(self._respond))

    def _respond(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        task = payload["response_format"]["json_schema"]["name"]
        self.materials[task] = payload["messages"][1]["content"]
        answer = self._answers[task].pop(0)
        limit = payload["max_tokens"]
        cut = answer.tokens > limit
        text = json.dumps(answer.content, ensure_ascii=False)
        print(
            f"  AI 呼叫 {task}：上限 {limit} tokens，這次要寫 {answer.tokens}"
            + ("，被截斷" if cut else "")
        )
        if payload.get("stream"):
            return _streamed(text)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length" if cut else "stop",
                        "message": {"content": text[: len(text) // 2] if cut else text},
                    }
                ]
            },
        )


def _streamed(text: str, size: int = 24) -> httpx.Response:
    """The same answer as server-sent events, ``size`` characters at a time."""
    pieces = [text[start : start + size] for start in range(0, len(text), size)]
    choices = [{"delta": {"content": piece}} for piece in pieces]
    choices.append({"delta": {}, "finish_reason": "stop"})
    events = [json.dumps({"choices": [choice]}) for choice in choices]
    body = "".join(f"data: {event}\n\n" for event in [*events, "[DONE]"])
    return httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, content=body.encode()
    )


def _topic() -> Topic:
    spec = next(row for row in c.DEMO_TOPICS if row.id == c.OPEN_TOPIC_ID)
    return Topic(
        id=spec.id,
        title=spec.title,
        inquiry_topic=spec.title,
        core_question=spec.core_question,
        inquiry_focus=spec.inquiry_focus,
        background_info=spec.background_info,
        exclusions=spec.exclusions,
        opening_message=spec.opening_message,
        content_language=c.CONTENT_LANGUAGE,
        model_id=c.MODEL_ID,
        age_band=spec.age_band,
        max_turns=spec.max_turns,
    )


def _messages(turns: int) -> list[DialogueMessage]:
    texts = [("ai", _topic().opening_message or "")]
    for answer, reply in exchanges_of(ARGUMENT, turns):
        texts += [("student", answer), ("ai", reply)]
    return [
        DialogueMessage(
            id=uuid.UUID(int=index + 1),
            session_id=c.SESSION_IN_PROGRESS,
            sender=sender,
            content=text,
        )
        for index, (sender, text) in enumerate(texts)
    ]


def _prompts() -> TurnPrompts:
    return TurnPrompts(
        validity=prompt_for(PromptStage.VALIDITY),
        status=prompt_for(PromptStage.STATUS),
        dialogue=prompt_for(PromptStage.DIALOGUE),
        ask_for_reason=prompt_for(PromptStage.ASK_FOR_REASON),
    )


def _status(turns: int, **changes: Any) -> dict[str, Any]:
    """The status answer after ``turns`` answers of the demo dialogue."""
    progress = progress_of(ARGUMENT, turns)
    if progress["coreAssessment"]:
        for server_field in ("assessedExchange", "statusReady"):
            progress["coreAssessment"].pop(server_field)
    return {
        "progress": {**progress, **changes},
        "status": "continue",
        "safetyLevel": "normal",
    }


async def _turn(
    model: ScriptedModel,
    answer: str,
    *,
    exchange: int,
    prompts: TurnPrompts | None = None,
    language: str | None = None,
    **callbacks: Any,
) -> TurnResult | None:
    """Run one real turn and print it; None when the turn failed."""
    topic = _topic()
    history = _messages(exchange - 1)
    print(f"  學生：{answer}")
    try:
        result = await run_turn(
            model.client,
            prompts=prompts or _prompts(),
            topic=topic,
            question=question_before(history, topic.core_question or ""),
            latest=answer,
            transcript_material=dialogue_record(history),
            previous_progress=progress_of(ARGUMENT, exchange - 1),
            exchange=exchange,
            model_id=c.MODEL_ID,
            validity_model=c.MODEL_ID,
            api_key="demo",
            language=language,
            **callbacks,
        )
    except ModelCallError as exc:
        print(f"  結果：這一回合失敗（{exc.reason}），學生會看到錯誤")
        return None
    reply = result.reply.replace("\n", "\n        ")
    print(f"  導魷：{reply}")
    return result


def _print_milestones(progress: dict[str, Any]) -> None:
    for name, label in MILESTONE_NAMES.items():
        row = progress[name]
        state = f"第 {row['evidenceExchange']} 回合" if row["met"] else "尚未完成"
        print(f"  {label}：{state}")


async def _bounded_context() -> None:
    print("AI 任務的 prompt 版本：")
    for stage in (PromptStage.VALIDITY, PromptStage.STATUS, PromptStage.DIALOGUE):
        print(f"  {stage.value}：{prompt_for(stage).version}")
    messages = _messages(9)
    summary = "學生認為 AI 可以先看作文，但分數要由老師決定並負責解釋。"
    model = ScriptedModel(dialogue_context_summary=[Answer({"summary": summary})] * 9)
    budget = settings.DIALOGUE_CONTEXT_TOKEN_BUDGET
    small = 5_400
    for limit in (budget, small):
        print(f"\n9 回合的對話，token 預算 {limit}：")
        with patch.object(settings, "DIALOGUE_CONTEXT_TOKEN_BUDGET", limit):
            context = await build_bounded_context(
                client=model.client,
                topic=_topic(),
                messages=messages,
                latest="我還是覺得老師要負責。",
                checkpoint=DialogueContextCheckpoint(None, 0, None, None),
                model_id=c.MODEL_ID,
                prompts=DialogueContextPrompts(
                    reply=prompt_for(PromptStage.DIALOGUE),
                    summary=prompt_for(PromptStage.DIALOGUE_CONTEXT_SUMMARY),
                ),
                api_key="demo",
            )
        if context.summary:
            print(f"  較早的 {context.summarized_message_count} 則訊息整理成摘要")
            print(f"  摘要：{context.summary}")
        else:
            print("  放得下，整段對話原文送出")


async def _catch_up() -> None:
    print("這段對話已經有 3 回合，但沒有進度紀錄。補算進度：")
    model = ScriptedModel(dialogue_status=Answer(_status(3)))
    progress = await catch_up_progress(
        model.client,
        prompt=prompt_for(PromptStage.STATUS),
        topic=_topic(),
        messages=_messages(3),
        model_id=c.MODEL_ID,
        api_key="demo",
    )
    _print_milestones(progress)


async def _report_snapshot() -> None:
    session = SimpleNamespace(
        id=c.SESSION_IN_PROGRESS,
        outcome="ended",
        ending_reason="student_requested_stop",
        goal_reached=False,
        completed_at=None,
    )
    progress = progress_of(ARGUMENT, 4)
    source = source_snapshot(session, _topic(), _messages(4), progress)
    print("要求報告時保存的進度：")
    _print_milestones(source["material"]["finalProgress"])
    progress["response"] = {"met": False, "evidenceExchange": None, "summary": ""}
    print("\n之後把對話的「回應挑戰」改成尚未完成，報告保存的進度：")
    _print_milestones(source["material"]["finalProgress"])


async def _partial_answer() -> None:
    print("回答不完整但有回應問題，進度分析要寫 2400 tokens。")
    print(f"這個 PR 之前上限是 1000，現在是 {_prompts().status.max_output_tokens}：")
    model = ScriptedModel(
        dialogue_validity=Answer(VALID),
        dialogue_status=Answer(_status(2), tokens=2400),
        dialogue_planning=Answer(CHALLENGE),
    )
    await _turn(model, "我不太確定，可能因為 AI 說不出扣分的理由。", exchange=2)


@contextmanager
def _demo_keys(pool: KeyPool) -> Iterator[None]:
    with patch.object(model_client, "server_key_pool", return_value=pool):
        yield


async def _key_rotation() -> None:
    print("現在系統 key 只用在管理員的「AI 事件分析」。")
    print("三把系統 key，A 用太快（429）、B 沒有額度（402）、C 正常：")
    failures = {"demo-key-a": 429, "demo-key-b": 402}

    def respond(request: httpx.Request) -> httpx.Response:
        key = request.headers["Authorization"].removeprefix("Bearer ")
        status = failures.get(key, 200)
        print(f"  使用 {key}：HTTP {status}")
        content = json.dumps({"summary": "完成"}, ensure_ascii=False)
        return httpx.Response(
            status, json={"choices": [{"message": {"content": content}}]}
        )

    client = OpenAIChatClient(httpx.MockTransport(respond))
    with _demo_keys(KeyPool(("demo-key-a", "demo-key-b", "demo-key-c"))):
        for number in (1, 2):
            print(f"\n第 {number} 次呼叫：")
            await client.complete_object(
                name="dialogue_context_summary",
                schema=model_client.CONTEXT_SUMMARY_SCHEMA,
                instructions="",
                material="",
                model=c.MODEL_ID,
                api_key=SYSTEM_KEY,
            )
    print("\nA 和 B 冷卻中，所以第 2 次直接用 C。")


async def _milestone_order() -> None:
    same_turn = {"met": True, "evidenceExchange": 3, "summary": ARGUMENT.challenge}
    status = _status(3, response=same_turn)
    print("AI 把「檢視挑戰」和「回應挑戰」都標在第 3 回合。")
    issues = validate_progress(status["progress"], 3).issues
    print(f"進度檢查找到 {len(issues)} 個問題：回應必須晚於挑戰。")
    print("這個 PR 之前，這一回合會回傳 502。現在：")
    model = ScriptedModel(
        dialogue_validity=Answer(VALID),
        dialogue_status=Answer(status),
        dialogue_planning=Answer(
            {"method": "invite_response", "content": c.ASK_RESPONSE}
        ),
    )
    result = await _turn(model, ARGUMENT.challenge, exchange=3)
    if result:
        _print_milestones(result.progress)


async def _reply_limit() -> None:
    current = _prompts()
    old = replace(current, dialogue=replace(current.dialogue, max_output_tokens=700))
    for label, prompts in (("之前，上限 700", old), ("現在", current)):
        print(f"{label}：")
        model = ScriptedModel(
            dialogue_validity=Answer(VALID),
            dialogue_status=Answer(_status(2)),
            dialogue_planning=Answer(CHALLENGE, tokens=1200),
        )
        await _turn(model, ARGUMENT.reason, exchange=2, prompts=prompts)
        print()
    print("這個 PR 調到 2000，PR 353 再調到現在的值。")


async def _missing_reason() -> None:
    for label, validity, answer in (
        ("沒有理由，會追問：", "no_reason", "我就是覺得不行。"),
        ("離題，會拉回問題：", "off_topic", "今天午餐吃什麼？"),
    ):
        print(label)
        model = ScriptedModel(
            dialogue_validity=Answer(
                {
                    "thinkingProgress": "這句話沒有回應 AI 評分的問題。",
                    "validity": validity,
                }
            ),
            dialogue_ask_for_reason=Answer(
                {"hint": "我想多了解你的想法。是什麼讓你覺得不行？"}
            ),
        )
        await _turn(model, answer, exchange=1)
        print()


async def _student_language() -> None:
    for label, language, answer, reply in (
        ("學生的語言是中文：", "zh-TW", ARGUMENT.reason, ARGUMENT.tutor_challenge),
        (
            "學生的語言是英文，活動仍是中文：",
            "en",
            c.ENGLISH[ARGUMENT.reason],
            "After a hundred essays a teacher is tired and grades unevenly. "
            "Is that still fairer than AI?",
        ),
        (
            "學生的語言是西班牙文，活動仍是中文：",
            "es",
            c.SPANISH[ARGUMENT.reason],
            "Después de cien redacciones, un docente está cansado y califica de forma "
            "irregular. ¿Sigue siendo más justo que la IA?",
        ),
    ):
        print(label)
        model = ScriptedModel(
            dialogue_validity=Answer(VALID),
            dialogue_status=Answer(_status(2)),
            dialogue_planning=Answer(
                {"method": "present_counterexample", "content": reply}
            ),
        )
        await _turn(model, answer, exchange=2, language=language)
        material = model.materials["dialogue_planning"].split("\n")[1]
        print(f"  送給 AI 的回覆語言：{json.loads(material)['interfaceLanguage']}\n")


async def _truncation_retry() -> None:
    print("進度分析要寫 6000 tokens，第一次放不下，會用較高的上限重試一次：")
    status = Answer(_status(2), tokens=6000)
    model = ScriptedModel(
        dialogue_validity=Answer(VALID),
        dialogue_status=[status, status],
        dialogue_planning=Answer(CHALLENGE),
    )
    await _turn(model, ARGUMENT.reason, exchange=2)


async def _streaming() -> None:
    stages = {"analyzing": "正在分析", "planning": "正在想下一個問題"}

    async def on_progress(stage: str) -> None:
        print(f"  畫面：{stages[stage]}")

    async def on_reply_text(text: str) -> None:
        print(f"  收到一段：{text}")

    model = ScriptedModel(
        dialogue_validity=Answer(VALID),
        dialogue_status=Answer(_status(2)),
        dialogue_planning=Answer(CHALLENGE),
    )
    await _turn(
        model,
        ARGUMENT.reason,
        exchange=2,
        on_progress=on_progress,
        on_reply_text=on_reply_text,
    )


async def _summary_language() -> None:
    print("全班都沒有可用的理由時，各語言活動的摘要說明：")
    for label, language in (("中文", "zh-TW"), ("英文", "en"), ("西班牙文", "es")):
        print(f"  {label}：{no_evidence_output(language)['overview']}")


REPLAYS: dict[int, Callable[[], Awaitable[None]]] = {
    250: _bounded_context,
    254: _catch_up,
    255: _report_snapshot,
    275: _partial_answer,
    278: _key_rotation,
    283: _milestone_order,
    298: _reply_limit,
    303: _missing_reason,
    323: _student_language,
    353: _truncation_retry,
    355: _streaming,
    420: _summary_language,
}


async def replay(number: int) -> None:
    if number not in REPLAYS:
        known = "、".join(str(pr) for pr in REPLAYS)
        raise SeedError(f"PR {number} 沒有對話重播。可以重播的 PR：{known}")
    # The replay prints failures itself.
    logging.getLogger("app.ai").setLevel(logging.ERROR)
    print("AI 的回答是預先寫好的，其他都是後端實際的程式。\n")
    await REPLAYS[number]()
