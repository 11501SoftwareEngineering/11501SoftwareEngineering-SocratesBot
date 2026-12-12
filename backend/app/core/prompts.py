"""Versioned system prompts for the backend's AI workflows.

Prompt instructions live in ``backend/app/core/prompts/<stage>.toml`` so
experimenters can edit wording without touching Python code. Each file declares
``version``, ``max_output_tokens`` and a multiline ``instructions`` string.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from tomllib import load
from types import MappingProxyType


class PromptStage(StrEnum):
    INQUIRY_DESIGN = "inquiry_design"
    OPENING = "opening"
    OPENING_TRANSLATION = "opening_translation"
    DIALOGUE = "dialogue"
    VALIDITY = "validity"
    ASK_FOR_REASON = "ask_for_reason"
    STATUS = "status"
    PERSONAL_REPORT = "personal_report"
    REPORT_TRANSLATION = "report_translation"
    CLASS_SUMMARY = "class_summary"
    # Appended to CLASS_SUMMARY only when the teacher regroups with guidance.
    CLASS_SUMMARY_GUIDANCE = "class_summary_guidance"
    SUMMARY_DISCUSSION = "summary_discussion"
    DIALOGUE_CONTEXT_SUMMARY = "dialogue_context_summary"
    DIALOGUE_LOOKUP = "dialogue_lookup"
    INCIDENT_TRIAGE = "incident_triage"
    INCIDENT_EXPERT_CLIENT_CONFIG = "incident_expert_client_config"
    INCIDENT_EXPERT_DATABASE_LOGIC = "incident_expert_database_logic"
    INCIDENT_EXPERT_PERFORMANCE_CONCURRENCY = "incident_expert_performance_concurrency"
    INCIDENT_SCRIPT = "incident_script"
    INCIDENT_SCRIPT_FIX = "incident_script_fix"
    INCIDENT_SCRIPT_RETHINK = "incident_script_rethink"


@dataclass(frozen=True)
class PromptDefinition:
    stage: PromptStage
    version: str
    instructions: str
    max_output_tokens: int


_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def _load(stage: PromptStage) -> PromptDefinition:
    path = _PROMPTS_DIR / f"{stage.value}.toml"
    with path.open("rb") as fh:
        data = load(fh)
    return PromptDefinition(
        stage=stage,
        version=data["version"],
        instructions=data["instructions"],
        max_output_tokens=data["max_output_tokens"],
    )


PROMPTS: Mapping[PromptStage, PromptDefinition] = MappingProxyType(
    {stage: _load(stage) for stage in PromptStage}
)


def prompt_for(stage: PromptStage) -> PromptDefinition:
    """Return the registered prompt used for one model task."""
    return PROMPTS[stage]
