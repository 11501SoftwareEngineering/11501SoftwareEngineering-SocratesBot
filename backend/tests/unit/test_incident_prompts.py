import json
import re

import pytest
from pydantic import BaseModel

from app.core.prompts import PromptStage, prompt_for
from app.schemas.incident_analysis import Analysis, Mode, Script, Triage
from app.services.incident_runner import EXPERTS

OUTPUTS: dict[PromptStage, type[BaseModel]] = {
    PromptStage.INCIDENT_TRIAGE: Triage,
    **dict.fromkeys(EXPERTS.values(), Analysis),
    PromptStage.INCIDENT_SCRIPT: Script,
    PromptStage.INCIDENT_SCRIPT_FIX: Script,
    PromptStage.INCIDENT_SCRIPT_RETHINK: Script,
}


def _model_shape(model: type[BaseModel]) -> dict:
    return {
        name: _model_shape(field.annotation)
        if isinstance(field.annotation, type)
        and issubclass(field.annotation, BaseModel)
        else None
        for name, field in model.model_fields.items()
    }


def _example_shape(example: dict) -> dict:
    return {
        key: _example_shape(value) if isinstance(value, dict) else None
        for key, value in example.items()
    }


def _example(stage: PromptStage) -> dict:
    match = re.search(r"```json\n(.*?)\n```", prompt_for(stage).instructions, re.S)
    assert match, f"{stage.value} has no JSON output format"
    return json.loads(match.group(1))


def test_every_incident_prompt_has_an_output_model() -> None:
    incident_stages = {s for s in PromptStage if s.value.startswith("incident_")}
    assert set(OUTPUTS) == incident_stages


@pytest.mark.parametrize("stage", list(OUTPUTS), ids=lambda stage: stage.value)
def test_the_json_format_in_the_prompt_is_the_one_the_backend_parses(
    stage: PromptStage,
) -> None:
    assert _example_shape(_example(stage)) == _model_shape(OUTPUTS[stage])


def test_triage_offers_exactly_the_modes_the_backend_accepts() -> None:
    offered = set(
        re.findall(r"MODE_[A-Z_]+", _example(PromptStage.INCIDENT_TRIAGE)["mode"])
    )
    assert offered == {mode.value for mode in Mode}
