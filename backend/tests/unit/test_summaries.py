from app.services.summary_text import public_summary, validate_summary


def test_published_text_omits_report_ids() -> None:
    draft = validate_summary(
        {
            "overview": "The class compared two accounts.",
            "viewpoint_summary": "Most revised the first claim.",
            "denominator": 2,
            "groups": [
                {
                    "name": "revised",
                    "conditions": "changed the claim",
                    "count": 1,
                    "percentage": 50,
                    "members": ["r1"],
                }
            ],
            "ungrouped": ["r2"],
        },
        {"r1": "report-1", "r2": "report-2"},
    )
    public = public_summary(draft)

    assert "report_ids" not in str(public)
    assert public["ungrouped_count"] == 1
