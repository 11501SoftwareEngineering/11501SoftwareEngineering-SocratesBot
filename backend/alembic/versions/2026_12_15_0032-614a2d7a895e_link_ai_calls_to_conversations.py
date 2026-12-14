"""Link AI calls to their activity and conversation; keep raw payloads.

Revision ID: 614a2d7a895e
Revises: e8107f0bb101
Create Date: 2026-12-15 00:32:47.008697+08:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "614a2d7a895e"
down_revision: str | Sequence[str] | None = "e8107f0bb101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("ai_usage_events", sa.Column("topic_id", sa.UUID(), nullable=True))
    op.add_column("ai_usage_events", sa.Column("session_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_ai_usage_events_topic_id_topics"),
        "ai_usage_events",
        "topics",
        ["topic_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_ai_usage_events_session_id_sessions"),
        "ai_usage_events",
        "sessions",
        ["session_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_ai_usage_topic_started", "ai_usage_events", ["topic_id", "started_at"]
    )
    op.create_index(
        "ix_ai_usage_session_started", "ai_usage_events", ["session_id", "started_at"]
    )
    op.create_table(
        "ai_usage_payloads",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("request_json", postgresql.JSONB(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=True),
        sa.Column(
            "response_truncated",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["ai_usage_events.id"],
            name=op.f("fk_ai_usage_payloads_event_id_ai_usage_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_ai_usage_payloads")),
    )
    op.create_index("ix_ai_usage_payloads_created", "ai_usage_payloads", ["created_at"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_ai_usage_payloads_created", table_name="ai_usage_payloads")
    op.drop_table("ai_usage_payloads")
    op.drop_index("ix_ai_usage_session_started", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_topic_started", table_name="ai_usage_events")
    op.drop_constraint(
        op.f("fk_ai_usage_events_session_id_sessions"),
        "ai_usage_events",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_ai_usage_events_topic_id_topics"),
        "ai_usage_events",
        type_="foreignkey",
    )
    op.drop_column("ai_usage_events", "session_id")
    op.drop_column("ai_usage_events", "topic_id")
