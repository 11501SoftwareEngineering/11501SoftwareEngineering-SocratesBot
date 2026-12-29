"""Native Stage3 parity and adversarial membership/evidence cases."""

from copy import deepcopy
from uuid import uuid4

import pytest

from app.services.central_synthesis import (
    classifiable,
    finalize,
    from_native,
    inquiry_key,
    model_material,
    no_evidence_output,
    validate_reports,
)
from app.services.dialogue_progress import empty_progress
from app.services.report_adapter import source_digest
from tests.unit.test_report_adapter import source, summary


def metadata(eligible=True, outcome="partial"):
    snapshot = source()
    progress = empty_progress()
    if eligible:
        for key in ("position", "reason"):
            progress[key] = {
                "met": True,
                "evidenceExchange": 1,
                "summary": "Needs differ",
            }
        progress["currentPosition"] = "Uncertain about equal shares"
        progress["reasonedUncertainty"] = "Different needs may justify different shares"
    snapshot["material"]["finalProgress"] = progress
    native = {**summary(), "outcome": outcome}
    return {
        "report_source": snapshot,
        "source_digest": source_digest(snapshot),
        "native_summary": native,
    }


def report(eligible=True, outcome="partial"):
    return from_native(str(uuid4()), metadata(eligible, outcome))


def long_metadata():
    data = metadata()
    source = data["report_source"]
    source["material"]["approvedInquiryBrief"]["targetExchanges"] = 15
    source["material"]["transcript"] = [
        {"id": f"m{i}", "role": "user", "content": f"Student answer {i}", "exchange": i}
        for i in range(1, 16)
    ]
    source["exchanges"] = [
        {
            "message_id": f"m{i}",
            "turn": i,
            "quote": f"Student answer {i}",
            "question": f"Question {i}",
        }
        for i in range(1, 16)
    ]
    return data


@pytest.mark.parametrize("field", ["assumptions", "alternatives"])
def test_synthesis_keeps_latest_ten_distinct_evidence_texts(field):
    data = long_metadata()
    progress = data["report_source"]["material"]["finalProgress"]
    progress[field] = [
        {"text": f"Evidence {i}", "evidenceExchanges": [i]} for i in range(1, 13)
    ] + [{"text": "Evidence 2", "evidenceExchanges": [15]}]
    data["source_digest"] = source_digest(data["report_source"])
    original = deepcopy(data)
    converted = from_native("report", data)
    expected = [f"Evidence {i}" for i in range(4, 13)] + ["Evidence 2"]
    assert getattr(converted, field) == expected
    assert model_material([converted], "en")["reports"][0][field] == expected
    assert 15 in converted.evidenceExchanges
    assert data == original


@pytest.mark.parametrize("strongest", ["Strongest overall reason", "Reason 15", ""])
def test_strongest_reason_does_not_displace_the_latest_accumulated_reason(strongest):
    data = long_metadata()
    progress = data["report_source"]["material"]["finalProgress"]
    progress["reasons"] = [
        {"text": f"Reason {i}", "evidenceExchanges": [i]} for i in range(1, 16)
    ]
    data["native_summary"]["strongestReason"] = strongest
    data["source_digest"] = source_digest(data["report_source"])
    converted = from_native("report", data)
    primary = strongest or progress["reason"]["summary"]
    expected_tail = (
        [f"Reason {i}" for i in range(6, 15)]
        if strongest == "Reason 15"
        else [f"Reason {i}" for i in range(7, 16)]
    )
    assert converted.reasons == [primary, *expected_tail]
    assert (
        model_material([converted], "en")["reports"][0]["reasons"] == converted.reasons
    )


def output(ids=None):
    return {
        "overview": "Students compared need and equality.",
        "viewpointSummary": "Students qualified equality by considering need.",
        "groups": []
        if ids is None
        else [
            {
                "label": "Needs matter",
                "description": "Equal shares may not meet unequal needs.",
                "reportIds": ids,
                "commonReasons": ["Needs differ"],
                "values": [],
                "assumptions": [],
                "internalDifferences": [],
            }
        ],
        "discussionQuestions": ["What makes a need relevant?"],
        "limitations": [],
    }


@pytest.mark.parametrize(
    "outcome,eligible",
    [
        ("complete", True),
        ("partial", True),
        ("interrupted", True),
        ("inconclusive", True),
    ],
)
def test_native_eligibility_preserves_partial_uncertainty(outcome, eligible):
    row = report(outcome=outcome)
    assert classifiable(row) is eligible
    assert row.outcome == "partial"
    assert row.reasonedUncertainty


def test_model_input_excludes_identity_and_raw_evidence():
    rows = [report(), report(False)]
    material = model_material(rows, "en")
    assert [r["reportId"] for r in material["reports"]] == ["report_1"]
    assert rows[0].id not in str(material) and rows[1].id not in str(material)
    assert "transcript" not in str(material) and "source_digest" not in str(material)
    assert material["interfaceLanguage"] == "en"


@pytest.mark.parametrize("ids", [["unknown"], ["report_1", "report_1"], ["report_2"]])
def test_reject_unknown_duplicate_and_ineligible_members(ids):
    with pytest.raises(ValueError):
        finalize(output(ids), [report(), report(False)], "en")


def test_reject_duplicate_across_groups_and_model_arithmetic():
    raw = output(["report_1"])
    raw["groups"].append(deepcopy(raw["groups"][0]))
    with pytest.raises(ValueError):
        finalize(raw, [report()], "en")
    raw = output(["report_1"])
    raw["groups"][0]["count"] = 9000
    with pytest.raises(ValueError):
        finalize(raw, [report()], "en")


def test_backend_counts_all_reports_and_retains_native_details():
    rows = [report(), report(False), report()]
    result = finalize(output(["report_1"]), rows, "en")
    assert result["denominator"] == 3
    assert result["groups"][0]["count"] == 1
    assert result["groups"][0]["percentage"] == 33.3
    assert result["ungrouped_report_ids"] == [r.id for r in rows[1:]]
    native = result["native_synthesis"]
    assert native["groups"][-1]["count"] == 2
    assert native["eligibleReports"] == 2
    assert native["discussionQuestions"] and native["limitations"]


def test_all_inconclusive_yields_honest_result():
    result = finalize(no_evidence_output("en"), [report(False, "inconclusive")], "en")
    assert result["groups"] == []
    assert result["native_synthesis"]["eligibleReports"] == 0
    assert result["native_synthesis"]["groups"][0]["kind"] == "still_exploring"


def test_spanish_messages_are_not_chinese():
    assert no_evidence_output("es")["overview"].startswith("No hay evidencia")
    result = finalize(no_evidence_output("es"), [report(False, "inconclusive")], "es")
    assert "Aún explorando" in str(result["native_synthesis"]["groups"])


@pytest.mark.parametrize("failure", ["digest", "future", "missing", "no_turns"])
def test_invalid_frozen_source_rejected(failure):
    value = metadata()
    if failure == "digest":
        value["source_digest"] = "bad"
    elif failure == "missing":
        del value["native_summary"]
    else:
        if failure == "future":
            value["report_source"]["material"]["finalProgress"]["position"][
                "evidenceExchange"
            ] = 9
        else:
            value["report_source"]["material"]["transcript"] = []
        value["source_digest"] = source_digest(value["report_source"])
    with pytest.raises((ValueError, KeyError)):
        from_native("report", value)


def test_mixed_inquiry_duplicate_and_size_rejected():
    first, second = report().model_dump(), report().model_dump()
    second["topicKey"] = "different"
    for rows in ([], [first, first], [first, second], [first] * 51):
        with pytest.raises(ValueError):
            validate_reports(rows)


def test_inquiry_fingerprint_ignores_spacing_but_not_settings():
    brief = source()["material"]["approvedInquiryBrief"]
    assert inquiry_key(brief) == inquiry_key(
        {**brief, "theme": "  " + brief["theme"] + "  "}
    )
    assert inquiry_key(brief) != inquiry_key({**brief, "targetExchanges": 15})


@pytest.mark.parametrize("field", ["theme", "inquiryQuestion", "inquiryFocus"])
def test_native_conversion_accepts_full_setup_text_limit(field):
    from app.schemas.inquiry import InquiryFields

    data = metadata()
    brief = data["report_source"]["material"]["approvedInquiryBrief"]
    brief[field] = "x" * 8000
    setup_field = {
        "theme": "topic",
        "inquiryQuestion": "core_question",
        "inquiryFocus": "inquiry_focus",
    }[field]
    InquiryFields.model_validate({setup_field: brief[field]})
    data["source_digest"] = source_digest(data["report_source"])
    converted = from_native(str(uuid4()), data)
    assert getattr(converted, field) == brief[field]
    assert validate_reports([converted.model_dump()])[0] == converted


def test_previous_groups_use_temporary_ids_of_classifiable_reports_only():
    from app.services.central_synthesis import previous_groups

    kept, unclear = report(), report(eligible=False)
    groups = [
        {
            "name": "Needs matter",
            "conditions": "Equal shares may not meet needs.",
            "report_ids": [kept.id, unclear.id, "missing-report", 7],
        },
        "not a group",
        {"name": None, "conditions": None, "report_ids": None},
    ]

    assert previous_groups(groups, [kept, unclear]) == [
        {
            "label": "Needs matter",
            "description": "Equal shares may not meet needs.",
            "reportIds": ["report_1"],
        },
        {"label": "", "description": "", "reportIds": []},
    ]


def test_ready_personal_report_and_class_synthesis_agree_despite_model_outcome():
    from tests.unit.test_report_adapter import _completed_source

    snapshot = _completed_source()
    raw = {
        **summary(),
        "outcome": "inconclusive",
        "workingPosition": "",
        "strongestReason": "",
        "challengeExamined": "",
        "revisionOrDefence": "",
    }
    converted = from_native(
        "report",
        {
            "report_source": snapshot,
            "source_digest": source_digest(snapshot),
            "native_summary": raw,
        },
    )
    assert converted.outcome == "complete"
    assert classifiable(converted)
    assert converted.challenge and converted.revisionOrDefence


def test_summary_sections_preserve_teacher_edits_and_separate_legacy_text():
    from app.services.summary_text import public_summary, summary_sections

    raw = output(["report_1"])
    raw["groups"][0]["internalDifferences"] = ["Some would share equally"]
    differing = finalize(raw, [report()], "en")
    differing.update(summary_sections(differing))
    assert differing["groups"][0]["internal_differences"] == [
        "Some would share equally"
    ]
    assert "Some would share equally" not in str(public_summary(differing))
    draft = finalize(output(["report_1"]), [report()], "en")
    assert draft["viewpoint_summary"] == output()["viewpointSummary"]
    native = draft["native_synthesis"]
    del native["viewpointSummary"]
    draft["viewpoint_summary"] = (
        "Needs matter: Equal shares may not meet unequal needs.\n"
        "Needs differ\nWhat makes a need relevant?"
    )
    public = public_summary({**draft, **summary_sections(draft)})
    assert public["viewpoint_summary"] == draft["overview"]
    assert public["groups"][0]["reasons"] == ["Needs differ"]
    assert public["discussion_questions"] == ["What makes a need relevant?"]
    assert "report_ids" not in str(public)
    generated = draft["viewpoint_summary"]
    draft["viewpoint_summary"] = f" {generated}\n"
    assert summary_sections(draft)["viewpoint_summary"] == draft["overview"]
    draft["viewpoint_summary"] = "Teacher's own wording"
    edited = summary_sections(draft)
    assert edited["viewpoint_summary"] == "Teacher's own wording"
    assert edited["discussion_questions"] == edited["limitations"] == []
    assert edited["groups"][0]["reasons"] == []


@pytest.mark.parametrize("new_overview", [None, "Teacher's new overview"])
def test_saving_legacy_summary_does_not_store_displayed_substitute(
    monkeypatch, new_overview
):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.services import summaries
    from app.services.summary_text import summary_sections

    body = finalize(output(["report_1"]), [report()], "en")
    del body["native_synthesis"]["viewpointSummary"]
    body["viewpoint_summary"] = (
        "Needs matter: Equal shares may not meet unequal needs.\n"
        "Needs differ\nWhat makes a need relevant?"
    )
    row = SimpleNamespace(topic_id=uuid4(), version=1, body=body)

    async def upsert(_db, **fields):
        return SimpleNamespace(**fields)

    monkeypatch.setattr(summaries.topic_crud, "lock_topic", AsyncMock())
    monkeypatch.setattr(
        summaries.summary_crud, "latest_summary", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(summaries.summary_crud, "upsert_summary_version", upsert)
    overview = new_overview or body["overview"]
    saved = asyncio.run(
        summaries._write_text(
            None,
            row,
            overview=overview,
            viewpoint_summary=body["overview"],
            summary_status="reviewed",
        )
    )
    sections = summary_sections(saved.body)
    assert saved.version == (2 if new_overview else 1)
    assert sections["viewpoint_summary"] == overview
    assert sections["discussion_questions"] == ["What makes a need relevant?"]


def test_teacher_section_edits_replace_the_generated_items(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from fastapi import HTTPException

    from app.services import summaries
    from app.services.summary_text import public_summary, summary_sections

    body = finalize(output(["report_1"]), [report()], "en")
    row = SimpleNamespace(topic_id=uuid4(), version=1, body=body)

    async def upsert(_db, **fields):
        return SimpleNamespace(**fields)

    monkeypatch.setattr(summaries.topic_crud, "lock_topic", AsyncMock())
    monkeypatch.setattr(
        summaries.summary_crud, "latest_summary", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(summaries.summary_crud, "upsert_summary_version", upsert)

    def write(edits):
        return asyncio.run(
            summaries._write_text(
                None,
                row,
                overview=body["overview"],
                viewpoint_summary=body["viewpoint_summary"],
                summary_status="draft",
                edits=edits,
            )
        )

    saved = write({"discussion_questions": [], "group_reasons": [["Edited reason"]]})
    public = public_summary({**saved.body, **summary_sections(saved.body)})
    assert saved.version == 2
    assert public["discussion_questions"] == []
    assert public["limitations"] == body["native_synthesis"]["limitations"]
    assert public["groups"][0]["reasons"] == ["Edited reason"]
    with pytest.raises(HTTPException) as caught:
        write({"group_reasons": []})
    assert caught.value.status_code == 409


def test_viewpoint_summary_must_be_independent_and_safe():
    from pydantic import ValidationError

    raw = output(["report_1"])
    del raw["viewpointSummary"]
    with pytest.raises(ValidationError):
        finalize(raw, [report()], "en")
    for text in (" ", "report_1"):
        raw["viewpointSummary"] = text
        with pytest.raises(ValueError):
            finalize(raw, [report()], "en")
