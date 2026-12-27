"""Shared ending/report policy, independent of model judgments."""

from app.services.dialogue_progress import (
    MILESTONES,
    core_question_ready,
    validate_progress,
)

MIN_FINISH_TURNS = 3
REPORT_OUTCOMES = frozenset({"completed", "ended"})


def milestones_ready(progress: dict | None, turns: int) -> bool:
    """The four ordered evidence checks, without core-question assessment."""
    if not isinstance(progress, dict) or turns < MIN_FINISH_TURNS:
        return False
    try:
        if not all(progress[name]["met"] is True for name in MILESTONES):
            return False
        return validate_progress(progress, turns).structurally_ready
    except (KeyError, TypeError, AttributeError):
        return False


def inquiry_ready(progress: dict | None, turns: int) -> bool:
    """Only fresh four-milestone AND core-question evidence permits ending."""
    return milestones_ready(progress, turns) and core_question_ready(progress, turns)


def lifecycle_fields(session, turns: int) -> dict:
    return {
        "report_eligible": session.outcome in REPORT_OUTCOMES,
        "ending_reason": getattr(session, "ending_reason", None),
        "can_finish_early": session.outcome == "open"
        and inquiry_ready((session.generation_meta or {}).get("progress"), turns),
    }
