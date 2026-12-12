"""Record AI call outcome, failure reason, course, latency and provider metadata.
Revision ID: 44ace55328a5
Revises: c24a81a8f55d
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "44ace55328a5"
down_revision = "c24a81a8f55d"
branch_labels = None
depends_on = None

_NULLABLE_COLUMNS = (
    ("error_reason", sa.String(64)),
    ("latency_ms", sa.Integer()),
    ("provider_request_id", sa.String(200)),
    ("actual_model", sa.String(200)),
    ("provider_name", sa.String(100)),
    ("finish_reason", sa.String(32)),
    ("reasoning_tokens", sa.BigInteger()),
    ("cached_tokens", sa.BigInteger()),
)


def upgrade() -> None:
    op.add_column(
        "ai_usage_events",
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
    )
    for name, type_ in _NULLABLE_COLUMNS:
        op.add_column("ai_usage_events", sa.Column(name, type_, nullable=True))
    op.add_column(
        "ai_usage_events",
        sa.Column("course_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_ai_usage_events_course_id_courses"),
        "ai_usage_events",
        "courses",
        ["course_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_ai_usage_events_status"),
        "ai_usage_events",
        "status IN ('pending', 'success', 'failed')",
    )
    op.create_index("ix_ai_usage_started", "ai_usage_events", ["started_at"])
    # Course filters and ON DELETE SET NULL from courses
    op.create_index(
        "ix_ai_usage_course_started", "ai_usage_events", ["course_id", "started_at"]
    )
    # Existing rows only know the HTTP status; output-validation failures stay success.
    op.execute(
        """
        UPDATE ai_usage_events SET
            status = CASE
                WHEN finished_at IS NULL THEN 'pending'
                WHEN http_status BETWEEN 200 AND 299 THEN 'success'
                ELSE 'failed'
            END,
            error_reason = CASE
                WHEN finished_at IS NULL OR http_status BETWEEN 200 AND 299 THEN NULL
                WHEN http_status IS NULL THEN 'no_response'
                ELSE 'http_' || http_status
            END
        """
    )


def downgrade() -> None:
    op.drop_index("ix_ai_usage_course_started", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_started", table_name="ai_usage_events")
    op.drop_constraint(
        op.f("ck_ai_usage_events_status"), "ai_usage_events", type_="check"
    )
    op.drop_constraint(
        op.f("fk_ai_usage_events_course_id_courses"),
        "ai_usage_events",
        type_="foreignkey",
    )
    op.drop_column("ai_usage_events", "course_id")
    for name, _ in reversed(_NULLABLE_COLUMNS):
        op.drop_column("ai_usage_events", name)
    op.drop_column("ai_usage_events", "status")
