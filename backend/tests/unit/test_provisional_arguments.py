"""Weak evidence still yields a provisional point; cap replies never re-question."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.dialogue_progress import empty_progress
from app.services.dialogue_turn import established_thinking, run_turn, turn_limit_reply
from app.services.report_adapter import project_summary, source_digest, source_snapshot
from tests.unit.test_dialogue_turn import (
    VALIDITY_NO,
    VALIDITY_NO_REASON,
    VALIDITY_YES,
    _prompts,
    _ready_progress,
    _topic,
)
from tests.unit.test_report_adapter import inputs, summary


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_one_referenced_weak_claim_is_not_erased_by_inconclusive_model_output():
    session, topic, messages = inputs()
    session.outcome, session.ending_reason = "ended", "turn_limit"
    progress = empty_progress()
    progress["position"] = {
        "met": True,
        "evidenceExchange": 1,
        "summary": "A tentative view.",
    }
    source = source_snapshot(session, topic, messages, progress)
    raw = summary()
    raw.update(
        outcome="inconclusive",
        workingPosition="",
        strongestReason="",
        reflection="Only a tentative claim was expressed.",
    )
    body, native = project_summary(raw, source)
    assert messages[0].content in body["final_viewpoint"]
    assert "turn 1" in body["final_viewpoint"]
    assert body["final_viewpoint"] in body["viewpoint_summary"]
    assert body["evidence_status"] == "partial"
    assert body["reasons"] == []
    assert body["limitations"]
    assert native == raw  # Preserve raw model output for audit.
    from app.services.reports import _report_body

    old_body = {
        **body,
        "final_viewpoint": "",
        "viewpoint_summary": "No interpretation.",
    }
    corrected = _report_body(
        SimpleNamespace(
            result_json=old_body,
            generation_meta={
                "report_source": source,
                "source_digest": source_digest(source),
                "native_summary": raw,
            },
        )
    )
    assert messages[0].content in corrected["final_viewpoint"]
    assert old_body["final_viewpoint"] == ""


def test_an_interpretable_model_claim_is_partial_even_without_four_milestones():
    session, topic, messages = inputs()
    session.outcome, session.ending_reason = "ended", "turn_limit"
    raw = summary()
    raw.update(
        outcome="inconclusive",
        workingPosition="AI should assist rather than replace thinking.",
    )
    body, _ = project_summary(
        raw, source_snapshot(session, topic, messages, empty_progress())
    )
    assert body["final_viewpoint"] == raw["workingPosition"]
    assert body["evidence_status"] == "partial"
    assert body["limitations"]


def test_unrelated_answers_do_not_get_an_invented_claim():
    session, topic, messages = inputs()
    messages[0].content = "Unrelated greeting."
    raw = summary()
    raw.update(
        outcome="inconclusive",
        workingPosition="",
        strongestReason="",
        reflection="Only unrelated answers were submitted.",
    )
    body, _ = project_summary(
        raw, source_snapshot(session, topic, messages, empty_progress())
    )
    assert body["final_viewpoint"] == ""
    assert body["evidence_status"] == "insufficient"


def test_prior_reason_context_is_bounded_and_has_only_past_references():
    progress = empty_progress()
    progress["currentPosition"] = "p" * 400
    progress["reasons"] = [
        {"text": "r" * 500, "evidenceExchanges": [7]},
        {"text": "future", "evidenceExchanges": [10]},
        {"text": "unsupported", "evidenceExchanges": []},
    ]
    context = established_thinking(progress, 10)
    assert len(context["currentPosition"]) == 240
    assert context["reasons"] == [{"text": "r" * 200, "evidenceExchanges": [7]}]


@pytest.mark.anyio
@pytest.mark.parametrize("validity", [VALIDITY_YES, VALIDITY_NO_REASON, VALIDITY_NO])
async def test_final_turn_records_what_is_available_and_never_asks_again(validity):
    topic = _topic()
    progress = _ready_progress()
    progress["reasons"] = [
        {
            "text": "Independently rebuilding the reasoning demonstrates personal analysis.",
            "evidenceExchanges": [7],
        }
    ]
    completion = AsyncMock(
        side_effect=[
            validity,
            {"progress": progress, "status": "continue", "safetyLevel": "normal"},
        ]
    )
    turn = await run_turn(
        SimpleNamespace(complete_object=completion),
        prompts=_prompts(),
        topic=topic,
        question="Why does independent analysis count?",
        latest="AI should assist thinking, not replace it.",
        transcript_material="record",
        previous_progress=progress,
        exchange=10,
        model_id="openai/gpt-4o-mini",
        validity_model="openai/gpt-4o-mini",
    )
    requests = [call.kwargs for call in completion.await_args_list]
    assert requests[0]["name"] == "dialogue_validity"
    material = json.loads(requests[0]["material"])
    assert material["establishedThinking"]["reasons"][0]["evidenceExchanges"] == [7]
    assert all(
        c["name"] not in {"dialogue_ask_for_reason", "dialogue_planning"}
        for c in requests
    )
    assert len(requests) == (1 if validity == VALIDITY_NO else 2)
    assert turn.reply == turn_limit_reply("en")
    assert "?" not in turn.reply
    assert turn.move == "consolidate"
    if validity != VALIDITY_NO:
        assert turn.progress["coreAssessment"]["assessedExchange"] == 10


@pytest.mark.parametrize("language", ["zh-TW", "en", "es"])
def test_fixed_turn_limit_copy_does_not_promise_completion_or_ask_questions(language):
    reply = turn_limit_reply(language)
    assert reply and "?" not in reply and "\uff1f" not in reply


def test_no_identifiable_claim_is_insufficient_even_if_model_calls_it_partial():
    session, topic, messages = inputs()
    messages[0].content = "Unrelated greeting."
    raw = summary()
    raw.update(
        outcome="partial",
        workingPosition="",
        strongestReason="",
        reflection="Only unrelated answers.",
    )
    body, _ = project_summary(
        raw, source_snapshot(session, topic, messages, empty_progress())
    )
    assert body["final_viewpoint"] == ""
    assert body["evidence_status"] == "insufficient"


@pytest.mark.anyio
async def test_report_version_counts_ready_reports_and_keeps_previous_during_retry(
    monkeypatch,
):
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.services import reports

    session = SimpleNamespace(
        id=uuid4(),
        topic_id=uuid4(),
        completed_at=None,
        ended_at=None,
        ending_reason="turn_limit",
        goal_reached=False,
    )
    first = SimpleNamespace(
        id=uuid4(),
        status="ready",
        result_json={"final_viewpoint": "First claim"},
        generation_meta={},
    )
    second = SimpleNamespace(
        id=uuid4(),
        status="ready",
        result_json={"final_viewpoint": "Reviewed claim"},
        generation_meta={},
    )
    monkeypatch.setattr(
        reports.report_crud, "student_turn_count", AsyncMock(return_value=10)
    )
    result = await reports._payload(AsyncMock(), session, [first, second])
    assert result["report"]["version"] == 2
    assert result["report"]["report_id"] == str(second.id)
    pending = SimpleNamespace(id=uuid4(), status="processing", result_json=None)
    result = await reports._payload(AsyncMock(), session, [first, second, pending])
    assert result["report"]["version"] == 2
    assert result["report_status"] == "processing"


def test_long_provisional_quote_is_bounded_but_original_evidence_preserved():
    session, topic, messages = inputs()
    messages[0].content = "學生觀點" * 1500
    progress = empty_progress()
    progress["position"] = {"met": True, "evidenceExchange": 1, "summary": "Claim"}
    raw = summary()
    raw["workingPosition"] = ""
    body, _ = project_summary(raw, source_snapshot(session, topic, messages, progress))
    assert len(body["final_viewpoint"]) < 650
    assert body["timeline"][0]["evidence"] == messages[0].content
