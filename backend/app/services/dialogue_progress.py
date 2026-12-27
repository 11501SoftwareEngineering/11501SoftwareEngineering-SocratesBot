"""Dialogue progress and structural readiness for Stage 2.

The model proposes progress each turn; the server decides readiness. A dialogue
is ready only when it has at least three student exchanges, all four milestones
are met with evidence from the dialogue so far, and the response milestone
follows the examination milestone. Voluntary ending also requires a fresh, evidenced core-question assessment and
an explicit current ready status; structure alone never permits ending.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MILESTONES = ("position", "reason", "examination", "response")
EVIDENCE_LISTS = (
    "definitions",
    "reasons",
    "assumptions",
    "alternatives",
    "counterexamples",
    "revisionsOrDefences",
)
MIN_READY_EXCHANGE = 3
MAX_EXCHANGE = 15
MAX_EVIDENCE_PER_UPDATE = 10
# One legacy catch-up plus at most one accepted update per student exchange.
MAX_SNAPSHOT_EVIDENCE = (MAX_EXCHANGE + 1) * MAX_EVIDENCE_PER_UPDATE
RESPONSE_ORDER_ISSUE = "The response milestone must follow the examination milestone."


def _empty_milestone() -> dict[str, Any]:
    return {"met": False, "evidenceExchange": None, "summary": ""}


def empty_progress() -> dict[str, Any]:
    return {
        "position": _empty_milestone(),
        "reason": _empty_milestone(),
        "examination": _empty_milestone(),
        "response": _empty_milestone(),
        "coreAssessment": None,
        "currentPosition": "",
        "reasonedUncertainty": "",
        "definitions": [],
        "reasons": [],
        "assumptions": [],
        "alternatives": [],
        "counterexamples": [],
        "revisionsOrDefences": [],
        "unresolvedQuestions": [],
        "focalTensionConnection": "",
        "dialogueMovement": "",
        "stalledTurns": 0,
    }


@dataclass(frozen=True)
class ProgressCheck:
    structurally_ready: bool
    issues: list[str]


def core_question_ready(progress: dict[str, Any], current_exchange: int) -> bool:
    """Require a fresh, evidenced answer/challenge/response to the core question."""
    assessment = progress.get("coreAssessment")
    if not isinstance(assessment, dict):
        return False
    refs = [
        assessment.get(key)
        for key in (
            "positionExchange",
            "challengeExchange",
            "responseExchange",
        )
    ]
    assessed = assessment.get("assessedExchange")
    return bool(
        type(assessed) is int
        and 1 <= assessed <= current_exchange
        and assessment.get("addressed") is True
        and assessment.get("statusReady") is True
        and assessment.get("gaps") == []
        and isinstance(assessment.get("summary"), str)
        and assessment["summary"].strip()
        and all(type(ref) is int and 1 <= ref <= assessed for ref in refs)
        and refs[2] > refs[1]
    )


def sample_progress_evidence(progress: dict[str, Any]) -> dict[str, Any]:
    """Show the model a bounded evidence sample. Stored evidence stays complete."""
    return {
        **progress,
        **{
            key: rows if len(rows) <= 3 else [rows[0], *rows[-2:]]
            for key in EVIDENCE_LISTS
            if (rows := progress.get(key)) is not None
        },
    }


def merge_progress(previous: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Apply supplied changes without letting the model erase earlier evidence."""
    merged = {**empty_progress(), **previous}
    for key, value in changes.items():
        if value is None:
            continue
        if key in EVIDENCE_LISTS:
            rows = list(merged[key])
            seen = {
                (row["text"].strip(), tuple(sorted(set(row["evidenceExchanges"]))))
                for row in rows
            }
            for row in value:
                signature = (
                    row["text"].strip(),
                    tuple(sorted(set(row["evidenceExchanges"]))),
                )
                if signature not in seen:
                    rows.append(row)
                    seen.add(signature)
            merged[key] = rows
        elif key not in MILESTONES or not merged[key]["met"]:
            merged[key] = value
    return merged


def evidence_reference_issues(
    progress: dict[str, Any], current_exchange: int
) -> list[str]:
    """Validate supplied fields before merging can discard an invalid proposal."""
    reference_fields = (*MILESTONES, *EVIDENCE_LISTS)
    supplied = {
        key: progress[key] for key in reference_fields if progress.get(key) is not None
    }
    for name in MILESTONES:
        supplied.setdefault(name, _empty_milestone())
    return _reference_issues(supplied, current_exchange)


def _reference_issues(progress: dict[str, Any], current_exchange: int) -> list[str]:
    issues: list[str] = []
    for name in MILESTONES:
        milestone = progress[name]
        evidence = milestone["evidenceExchange"]
        if milestone["met"] and (
            type(evidence) is not int or not 1 <= evidence <= current_exchange
        ):
            issues.append(f"{name} has no valid student-exchange evidence.")
        if not milestone["met"] and evidence is not None:
            issues.append(f"{name} is unmet but still cites evidence.")
    for name in EVIDENCE_LISTS:
        for item in progress.get(name, []):
            refs = item.get("evidenceExchanges", [])
            if any(
                type(ref) is not int or not 1 <= ref <= current_exchange for ref in refs
            ):
                issues.append(f"{name} cites an invalid student exchange.")
    return issues


def validate_progress(progress: dict[str, Any], current_exchange: int) -> ProgressCheck:
    issues = _reference_issues(progress, current_exchange)
    response = progress["response"]
    examination = progress["examination"]
    if (
        response["met"]
        and examination["met"]
        and (response["evidenceExchange"] or 0)
        <= (examination["evidenceExchange"] or 0)
    ):
        issues.append(RESPONSE_ORDER_ISSUE)
    all_met = all(progress[name]["met"] for name in MILESTONES)
    ready = current_exchange >= MIN_READY_EXCHANGE and all_met and not issues
    return ProgressCheck(structurally_ready=ready, issues=issues)


def defer_unordered_response(
    progress: dict[str, Any], current_exchange: int
) -> dict[str, Any]:
    """Keep a valid examination but defer a response that does not follow it.

    This only removes an unsupported completion claim. Never move evidence to
    another turn, promote a milestone, or conceal other evidence errors.
    """
    if validate_progress(progress, current_exchange).issues != [RESPONSE_ORDER_ISSUE]:
        return progress
    return {**progress, "response": _empty_milestone()}


def reset_milestones(progress: dict[str, Any]) -> dict[str, Any]:
    """Return progress with every milestone unmet, keeping the evidence lists."""
    return {
        **progress,
        **{name: _empty_milestone() for name in MILESTONES},
    }
