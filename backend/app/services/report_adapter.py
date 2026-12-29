"""Native lab report and a compatibility projection; no lifecycle decisions."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.services.dialogue_lifecycle import inquiry_ready
from app.services.dialogue_progress import validate_progress
from app.services.dialogue_turn import ProgressOut, brief_of


class NativeSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    outcome: Literal["complete", "partial", "interrupted", "inconclusive"]
    workingPosition: str = Field(max_length=1800)
    strongestReason: str = Field(max_length=1800)
    challengeExamined: str = Field(max_length=1800)
    revisionOrDefence: str = Field(max_length=1800)
    focalTensionConnection: str = Field(max_length=1800)
    remainingQuestion: str = Field(max_length=1800)
    reflection: str = Field(max_length=3500)
    unmetElements: list[str] = Field(max_length=8)


NATIVE_SCHEMA = NativeSummary.model_json_schema()
NATIVE_SCHEMA["properties"]["unmetElements"]["items"]["maxLength"] = 800


def source_snapshot(session, topic, messages, progress: dict | None) -> dict:
    if session.outcome not in {"completed", "ended"}:
        raise ValueError("Report source is not completed")
    transcript, exchanges = [], []
    turn, question = 0, topic.opening_message or ""
    seen = set()
    for message in messages:
        if message.session_id != session.id or str(message.id) in seen:
            raise ValueError("Invalid report message ownership or duplicate")
        seen.add(str(message.id))
        if message.sender == "student":
            turn += 1
            exchanges.append(
                {
                    "turn": turn,
                    "message_id": str(message.id),
                    "question": question,
                    "quote": message.content,
                }
            )
            role = "user"
        elif message.sender == "ai":
            question = message.content
            role = "assistant"
        else:
            raise ValueError("Unknown report message role")
        transcript.append(
            {
                "id": f"m{len(transcript) + 1}",
                "role": role,
                "content": message.content,
                "exchange": turn,
            }
        )
    if progress is not None:
        progress = ProgressOut.model_validate(progress).model_dump(by_alias=True)
        if validate_progress(progress, turn).issues:
            raise ValueError("Invalid report progress evidence")
    # JSON round-trip prevents later mutation of ORM JSON dictionaries.
    return json.loads(
        json.dumps(
            {
                "schema_version": "native-report-source-v1",
                "model_id": topic.model_id or settings.OPENROUTER_DEFAULT_MODEL,
                "material": {
                    "interfaceLanguage": topic.content_language
                    or settings.DEFAULT_LANGUAGE_CODE,
                    "approvedInquiryBrief": brief_of(topic),
                    "transcript": transcript,
                    "finalProgress": progress,
                    "endingReason": getattr(session, "ending_reason", None)
                    or "completed",
                    "goalReached": getattr(session, "goal_reached", False),
                },
                "exchanges": exchanges,
                "completed_at": session.completed_at.isoformat()
                if session.completed_at
                else None,
            },
            ensure_ascii=False,
        )
    )


def source_digest(source: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            source, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()


def _observed_summary(native: NativeSummary, position: str | None = None) -> str:
    """Summarize the student's expressed position and supporting reasoning.

    Keep qualifications/uncertainty verbatim. Reflection and legacy challenge/
    response prose may append assessor caveats. Those sections stay separately
    readable; they must not contaminate the viewpoint summary. Native texts also
    use the report language, unlike progress which can use a prior chat language.
    """
    parts = [
        text.strip()
        for text in (
            native.workingPosition if position is None else position,
            native.strongestReason,
        )
        if text.strip()
    ]
    return "\n\n".join(dict.fromkeys(parts)) or native.reflection


def _quote_excerpt(text: str) -> str:
    text = text.strip()
    return text if len(text) <= 500 else text[:497] + "…"


def project_summary(raw: dict, source: dict) -> tuple[dict, dict]:
    native = NativeSummary.model_validate(raw)
    if any(len(item) > 800 for item in native.unmetElements):
        raise ValueError("Report limitation is too long")
    exchanges = source["exchanges"]
    progress = source["material"]["finalProgress"]
    structurally_ready = inquiry_ready(progress, len(exchanges))
    # Preserve the provider result for audit; fill omitted evidenced fields
    # from the frozen, validated progress or a bounded verbatim excerpt.
    original = native.model_dump()
    if structurally_ready:
        fields = {
            "workingPosition": "position",
            "strongestReason": "reason",
            "challengeExamined": "examination",
            "revisionOrDefence": "response",
        }
        updates = {}
        for field, key in fields.items():
            if not getattr(native, field).strip():
                milestone = progress[key]
                row = next(
                    r for r in exchanges if r["turn"] == milestone["evidenceExchange"]
                )
                updates[field] = milestone["summary"].strip()[:500] or _quote_excerpt(
                    row["quote"]
                )
        native = native.model_copy(update=updates)
    position = native.workingPosition.strip() if exchanges else ""
    if not structurally_ready and not position:
        # A weak but referenced student claim must not disappear just because
        # the report model leaves its interpretation blank. Quote, never infer.
        milestone = (progress or {}).get("position") or {}
        reference = milestone.get("evidenceExchange")
        row = next(
            (
                row
                for row in exchanges
                if type(reference) is int and row["turn"] == reference
            ),
            None,
        )
        if milestone.get("met") is True and row and row["quote"].strip():
            language = source["material"].get("interfaceLanguage", "zh-TW")
            labels = {
                "zh-TW": f"第 {reference} 回合可辨認的暫定主張 (學生原文)",
                "en": f"Provisional claim evidenced in turn {reference} (student's words)",
                "es": f"Postura provisional del turno {reference} (palabras del estudiante)",
            }
            position = (
                f"{labels.get(language, labels['en'])}: {_quote_excerpt(row['quote'])}"
            )
    has_argument = bool(exchanges and position)
    if (
        not structurally_ready
        and not has_argument
        and native.outcome == "inconclusive"
        and (not native.reflection.strip() or not native.unmetElements)
    ):
        raise ValueError(
            "Inconclusive report must explain observed evidence and limitations"
        )
    evidence = "partial" if has_argument else "insufficient"
    if structurally_ready:
        evidence = "sufficient"
    limitations = list(native.unmetElements)
    if not structurally_ready and not limitations:
        language = source["material"].get("interfaceLanguage", "zh-TW")
        limitations = [
            {
                "zh-TW": "尚未有有效且完整的核心問題檢核,不能確認核心問題及相關挑戰已處理完成。",
                "en": "A complete, evidenced core-question assessment is not available; resolution of the core question and its challenge is unconfirmed.",
                "es": "No hay una evaluación completa y fundamentada de la pregunta central; no se ha confirmado su resolución ni la del desafío relacionado.",
            }.get(language, "核心問題及相關挑戰尚未確認處理完成。")
        ]
    # Only extensions are follow-ups. A core gap must remain a limitation.
    open_questions = list(
        dict.fromkeys(
            text.strip()
            for text in [
                native.remainingQuestion,
                *(native.unmetElements if structurally_ready else []),
            ]
            if text.strip()
        )
    )
    challenges = []
    if native.challengeExamined and progress and progress["examination"]["met"]:
        challenges = [
            {
                "challenge": native.challengeExamined,
                "responded": progress["response"]["met"],
            }
        ]
    body = {
        # These fields describe observed student thinking. Free-form reflection
        # can mix it with an assessor's extensions, even in old complete reports.
        # Do not strip words such as "uncertain": they may be the student's view.
        "viewpoint_summary": _observed_summary(native, position),
        "final_viewpoint": position,
        "viewpoint_status": "",  # Native summary does not classify viewpoint change.
        "reasons": [native.strongestReason] if native.strongestReason else [],
        "strongest_reason": native.strongestReason,
        "challenges": challenges,
        "revision_or_defense": native.revisionOrDefence,
        "focus_connection": native.focalTensionConnection,
        "other_perspectives": "",  # A personal report has no classmate evidence.
        "open_questions": open_questions,
        "evidence_status": evidence,
        "limitations": "" if structurally_ready else "\n".join(limitations),
        "timeline": [
            {
                "turn": row["turn"],
                "question": row["question"],
                "evidence": row["quote"],
                "viewpoint_before": "",
                "viewpoint_after": "",
                "change_type": "",
                "attribution": "none",
                "evidence_reference": {
                    key: row[key] for key in ("message_id", "turn", "quote")
                },
            }
            for row in exchanges
        ],
    }
    return body, original


def no_responses_summary(language: str) -> dict:
    """An empty transcript supports no interpretation and requires no provider."""
    english = language == "en"
    return {
        "outcome": "inconclusive",
        "workingPosition": "",
        "strongestReason": "",
        "challengeExamined": "",
        "revisionOrDefence": "",
        "focalTensionConnection": "",
        "remainingQuestion": "",
        "reflection": "No student responses were submitted; there is no evidence to assess."
        if english
        else "學生尚未提交任何回答,沒有可供評估的對話證據。",
        "unmetElements": [
            "No student responses; excluded as a nonparticipant from class-summary counts."
            if english
            else "未提交學生回答;不計入全班摘要的參與者分母。"
        ],
    }
