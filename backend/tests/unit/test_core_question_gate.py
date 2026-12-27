"""Voluntary ending requires fresh evidence on the actual core inquiry."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services.dialogue import ReplyRejected, _stream, apply_end
from app.services.dialogue_lifecycle import inquiry_ready, milestones_ready
from app.services.dialogue_progress import empty_progress
from app.services.dialogue_turn import planning_material, run_turn
from app.services.model_client import ModelCallError
from app.services.report_adapter import project_summary
from tests.unit.test_dialogue_turn import (
    VALIDITY_YES,
    _prompts,
    _ready_progress,
    _topic,
)
from tests.unit.test_report_adapter import _completed_source, summary


@pytest.fixture
def anyio_backend():
    return "asyncio"


def gap_progress():
    progress = _ready_progress()
    progress["coreAssessment"].update(
        addressed=False,
        responseExchange=None,
        gaps=[
            "Does AI composing most of the argument replace the student's own analysis?"
        ],
        summary="The student only addressed explanations of terminology.",
    )
    return progress


@pytest.mark.parametrize("action", ["finish", "complete"])
def test_all_four_and_latched_goal_cannot_bypass_core_gap(action):
    progress = gap_progress()
    assert milestones_ready(progress, 3)
    assert not inquiry_ready(progress, 3)
    with pytest.raises(ReplyRejected) as caught:
        apply_end(
            action,
            outcome="open",
            status_value="IN_PROGRESS",
            goal_reached=True,
            completed_turns=3,
            progress=progress,
        )
    assert caught.value.status_code == 409
    assert caught.value.detail == "Inquiry core question is not resolved"
    done = _stream(
        message_id=uuid4(),
        text="Question?",
        completed_turns=3,
        is_completed=False,
        awaiting_end_consent=True,
        goal_reached=True,
        progress=progress,
    )
    assert not done.can_finish_early and not done.awaiting_end_consent


@pytest.mark.parametrize(
    "change",
    [
        {"addressed": False},
        {"statusReady": False},
        {"gaps": ["A necessary core gap"]},
        {"assessedExchange": 2},
        {"assessedExchange": None},
        {"summary": " "},
        {"positionExchange": None},
        {"positionExchange": 15},
        {"challengeExchange": 3},
        {"responseExchange": 2},
        {"responseExchange": True},
    ],
)
def test_invalid_or_stale_core_assessment_cannot_allow_ending(change):
    progress = _ready_progress()
    progress["coreAssessment"].update(change)
    assert not inquiry_ready(progress, 3)


def test_legacy_unknown_core_check_is_not_ready_and_extensions_are_not_core_gaps():
    progress = _ready_progress()
    progress["coreAssessment"] = None
    assert not inquiry_ready(progress, 3)
    progress = _ready_progress()
    progress["unresolvedQuestions"] = [
        "How might a different school approach a different topic?"
    ]
    assert inquiry_ready(progress, 3)


async def run_with(client, progress=None, exchange=3, topic=None):
    return await run_turn(
        client,
        prompts=_prompts(),
        topic=topic or _topic(),
        question="What about the core issue?",
        latest="Because...",
        transcript_material="record",
        previous_progress=progress,
        exchange=exchange,
        model_id="openai/gpt-4o-mini",
        validity_model="openai/gpt-4o-mini",
    )


@pytest.mark.anyio
async def test_core_gap_drives_next_question_even_if_model_says_ready():
    progress = gap_progress()
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {"progress": progress, "status": "ready", "safetyLevel": "normal"},
            {
                "method": "address_core_gap",
                "content": "How does composing most of the argument compare with explaining terms?",
            },
        ]
    )
    turn = await run_with(SimpleNamespace(complete_object=completion))
    request = completion.await_args.kwargs
    material = json.loads(request["material"])
    assert material["milestoneGuidance"]["priorityMilestone"] == "core_question"
    assert (
        material["coreQuestionGuidance"]["priorityGap"]
        == progress["coreAssessment"]["gaps"][0]
    )
    assert request["schema"]["properties"]["method"]["enum"] == ["address_core_gap"]
    assert not turn.goal_reached and turn.status == "continue"
    assert not inquiry_ready(turn.progress, 3)


@pytest.mark.anyio
async def test_core_gap_cannot_generate_a_completion_or_unrelated_move():
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {"progress": gap_progress(), "status": "ready", "safetyLevel": "normal"},
            {"method": "consolidate", "content": "You may finish."},
        ]
    )
    with pytest.raises(ModelCallError) as caught:
        await run_with(SimpleNamespace(complete_object=completion))
    assert caught.value.reason == "invalid_core_guidance"


@pytest.mark.anyio
@pytest.mark.parametrize("resolved", [False, True])
async def test_null_does_not_reuse_old_core_permission_and_resolved_gap_can_close(
    resolved,
):
    before = _ready_progress()
    delta = dict.fromkeys(before)
    if resolved:
        delta["coreAssessment"] = deepcopy(before["coreAssessment"])
        delta["coreAssessment"].update(responseExchange=4, assessedExchange=15)
    method = "consolidate" if resolved else "address_core_gap"
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {"progress": delta, "status": "ready", "safetyLevel": "normal"},
            {"method": method, "content": "A core-focused response."},
        ]
    )
    turn = await run_with(
        SimpleNamespace(complete_object=completion), before, exchange=4
    )
    assert turn.goal_reached is resolved
    assert inquiry_ready(turn.progress, 4) is resolved
    if resolved:
        assert turn.progress["coreAssessment"]["assessedExchange"] == 4
    else:
        assert turn.progress["coreAssessment"] is None
    assert before["coreAssessment"]["assessedExchange"] == 3


@pytest.mark.anyio
async def test_turn_cap_closes_without_opening_another_core_question():
    topic = _topic()
    topic.max_turns = 3
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {"progress": gap_progress(), "status": "ready", "safetyLevel": "normal"},
            {
                "method": "consolidate",
                "content": "The dialogue stops at its cap with a core gap remaining.",
            },
        ]
    )
    turn = await run_with(SimpleNamespace(complete_object=completion), topic=topic)
    assert completion.await_args.kwargs["name"] == "dialogue_status"
    assert completion.await_count == 2
    assert "?" not in turn.reply
    assert not turn.goal_reached
    assert turn.progress["coreAssessment"]["gaps"]


def test_report_retains_core_gap_in_limitations_instead_of_claiming_complete():
    source = _completed_source()
    source["material"]["finalProgress"] = gap_progress()
    raw = summary()
    raw.update(
        outcome="complete",
        challengeExamined="Only terminology was considered.",
        revisionOrDefence="Terminology was compared to searching Google.",
        unmetElements=gap_progress()["coreAssessment"]["gaps"],
    )
    body, _ = project_summary(raw, source)
    assert body["evidence_status"] == "partial"
    assert raw["unmetElements"][0] in body["limitations"]
    assert raw["unmetElements"][0] not in body["open_questions"]
    raw["unmetElements"] = []
    body, _ = project_summary(raw, source)
    assert body["evidence_status"] == "partial" and body["limitations"]


def test_skipped_turn_keeps_last_valid_assessment():
    assert inquiry_ready(_ready_progress(), 4)


def test_missing_milestone_takes_priority_over_core_gap():
    progress = gap_progress()
    progress["response"] = empty_progress()["response"]
    material = json.loads(
        planning_material(_topic(), "record", progress=progress, exchange=3)
    )
    assert material["milestoneGuidance"]["priorityMilestone"] == "response"
    assert material["milestoneGuidance"]["action"] == "focus_missing_milestone"
