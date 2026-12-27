"""Current evidence guides the next turn and gates voluntary ending."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services.dialogue import ReplyRejected, _stream, apply_end
from app.services.dialogue_lifecycle import inquiry_ready, lifecycle_fields
from app.services.dialogue_progress import MILESTONES, empty_progress
from app.services.dialogue_turn import planning_material, run_turn
from tests.unit.test_dialogue_turn import (
    PLANNING,
    VALIDITY_YES,
    _prompts,
    _ready_progress,
    _topic,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.parametrize("missing", MILESTONES)
@pytest.mark.parametrize("action", ["finish", "complete"])
def test_missing_current_milestone_cannot_be_bypassed_by_historical_goal(
    missing, action
):
    progress = _ready_progress()
    progress[missing] = empty_progress()[missing]
    session = SimpleNamespace(outcome="open", generation_meta={"progress": progress})
    assert not lifecycle_fields(session, 10)["can_finish_early"]
    done = _stream(
        message_id=uuid4(),
        text="Question?",
        completed_turns=10,
        is_completed=False,
        awaiting_end_consent=True,
        goal_reached=True,
        progress=progress,
    )
    assert not done.can_finish_early and not done.awaiting_end_consent
    with pytest.raises(ReplyRejected) as caught:
        apply_end(
            action,
            outcome="open",
            status_value="IN_PROGRESS",
            goal_reached=True,
            completed_turns=10,
            progress=progress,
        )
    assert caught.value.status_code == 409


@pytest.mark.parametrize("progress", [None, {}, {"position": None}])
def test_legacy_or_malformed_progress_does_not_allow_ending(progress):
    assert not inquiry_ready(progress, 15)


def test_order_and_real_evidence_still_required():
    progress = _ready_progress()
    progress["response"]["evidenceExchange"] = 2
    assert not inquiry_ready(progress, 3)
    progress["response"]["evidenceExchange"] = 4
    assert not inquiry_ready(progress, 3)
    progress["response"]["evidenceExchange"] = 3
    assert inquiry_ready(progress, 3)
    result = apply_end(
        "complete",
        outcome="open",
        status_value="IN_PROGRESS",
        goal_reached=True,
        completed_turns=3,
        progress=progress,
    )
    assert result[0] == "completed"
    done = _stream(
        message_id=uuid4(),
        text="Closing",
        completed_turns=3,
        is_completed=False,
        awaiting_end_consent=True,
        progress=progress,
    )
    assert done.can_finish_early and done.awaiting_end_consent


@pytest.mark.anyio
@pytest.mark.parametrize(
    "count,method",
    [
        (0, "clarify_position"),
        (1, "elicit_reason"),
        (2, "present_counterexample"),
        (3, "invite_response"),
        (4, "consolidate"),
    ],
)
async def test_planner_receives_this_turn_validated_milestones(count, method):
    progress = _ready_progress()
    for name in MILESTONES[count:]:
        progress[name] = empty_progress()[name]
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {
                "progress": progress,
                "status": "ready" if count == 4 else "continue",
                "safetyLevel": "normal",
            },
            {"method": method, "content": "A targeted next question?"},
        ]
    )
    turn = await run_turn(
        SimpleNamespace(complete_object=completion),
        prompts=_prompts(),
        topic=_topic(),
        question="Why?",
        latest="Because it is fair.",
        transcript_material="transcript",
        previous_progress=None,
        exchange=3,
        model_id="openai/gpt-4o-mini",
        validity_model="openai/gpt-4o-mini",
    )
    material = json.loads(completion.await_args_list[-1].kwargs["material"])
    assert material["currentProgress"] == {
        name: {key: progress[name][key] for key in ("met", "evidenceExchange")}
        for name in MILESTONES
    }
    guide = material["milestoneGuidance"]
    assert guide["unmetMilestones"] == list(MILESTONES[count:])
    assert guide["priorityMilestone"] == (MILESTONES[count] if count < 4 else None)
    assert guide["remainingStudentTurns"] == 7
    assert turn.move == method
    assert "summary" not in material["currentProgress"]["reason"]
    assert material["dialogueRecord"] == "transcript"


@pytest.mark.anyio
async def test_same_turn_response_is_deferred_before_next_question():
    progress = _ready_progress()
    progress["examination"]["evidenceExchange"] = 3
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {"progress": progress, "status": "ready", "safetyLevel": "normal"},
            {"method": "invite_response", "content": "How would you revise your view?"},
        ]
    )
    turn = await run_turn(
        SimpleNamespace(complete_object=completion),
        prompts=_prompts(),
        topic=_topic(),
        question="Why?",
        latest="Because...",
        transcript_material="transcript",
        previous_progress=None,
        exchange=3,
        model_id="openai/gpt-4o-mini",
        validity_model="openai/gpt-4o-mini",
    )
    material = json.loads(completion.await_args_list[-1].kwargs["material"])
    assert material["currentProgress"]["response"]["met"] is False
    assert material["milestoneGuidance"]["priorityMilestone"] == "response"
    assert not turn.goal_reached


@pytest.mark.anyio
async def test_latest_delta_and_previous_evidence_are_both_used_in_planning():
    previous = _ready_progress()
    for name in ("examination", "response"):
        previous[name] = empty_progress()[name]
    delta = dict.fromkeys(previous)
    delta["examination"] = deepcopy(_ready_progress()["examination"])
    completion = AsyncMock(
        side_effect=[
            VALIDITY_YES,
            {"progress": delta, "status": "continue", "safetyLevel": "normal"},
            PLANNING,
        ]
    )
    await run_turn(
        SimpleNamespace(complete_object=completion),
        prompts=_prompts(),
        topic=_topic(),
        question="Why?",
        latest="Because...",
        transcript_material="transcript",
        previous_progress=previous,
        exchange=3,
        model_id="openai/gpt-4o-mini",
        validity_model="openai/gpt-4o-mini",
    )
    material = json.loads(completion.await_args_list[-1].kwargs["material"])
    assert material["milestoneGuidance"]["unmetMilestones"] == ["response"]
    assert material["currentProgress"]["position"]["met"] is True
    assert previous["examination"]["met"] is False


def test_turn_limit_guidance_closes_without_marking_missing_evidence_as_met():
    progress = empty_progress()
    material = json.loads(
        planning_material(_topic(), "record", progress=progress, exchange=10)
    )
    assert material["milestoneGuidance"]["action"] == "close_at_turn_limit"
    assert material["milestoneGuidance"]["remainingStudentTurns"] == 0
    assert material["milestoneGuidance"]["unmetMilestones"] == list(MILESTONES)
    assert not inquiry_ready(progress, 10)
