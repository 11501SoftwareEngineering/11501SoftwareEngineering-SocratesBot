"""add lookup messages for the student side lookup chat (#309)

Revision ID: e8107f0bb101
Revises: 44ace55328a5
Create Date: 2026-12-08 11:00:00.000000+08:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8107f0bb101"
down_revision: str | Sequence[str] | None = "44ace55328a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "lookup_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("sender", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("generation_meta", postgresql.JSONB(), nullable=True),
        sa.Column("request_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sender IN ('ai', 'student')", name=op.f("ck_lookup_messages_sender")
        ),
        sa.CheckConstraint(
            "generation_meta IS NULL OR jsonb_typeof(generation_meta) = 'object'",
            name=op.f("ck_lookup_messages_generation_meta_object"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.id"],
            name=op.f("fk_lookup_messages_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lookup_messages")),
        sa.UniqueConstraint(
            "session_id",
            "request_id",
            name="uq_lookup_messages_session_id_request_id",
        ),
    )
    op.create_index(
        op.f("ix_lookup_messages_session_id"),
        "lookup_messages",
        ["session_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_lookup_messages_session_id"), table_name="lookup_messages")
    op.drop_table("lookup_messages")
