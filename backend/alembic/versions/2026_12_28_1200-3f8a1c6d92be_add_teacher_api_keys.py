"""Let a teacher store several API keys.

Revision ID: 3f8a1c6d92be
Revises: 614a2d7a895e
Create Date: 2026-12-28 12:00:00.000000+08:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3f8a1c6d92be"
down_revision: str | Sequence[str] | None = "614a2d7a895e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Move each stored key into ``teacher_api_keys`` as the first choice."""
    op.create_table(
        "teacher_api_keys",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("masked_key", sa.String(length=16), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_teacher_api_keys_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_teacher_api_keys")),
    )
    op.create_index("ix_teacher_api_keys_user_id", "teacher_api_keys", ["user_id"])
    op.execute(
        """
        INSERT INTO teacher_api_keys
            (id, user_id, ciphertext, masked_key, position, created_at)
        SELECT gen_random_uuid(), user_id, api_key_ciphertext,
               COALESCE(masked_key, '...'), 0, COALESCE(key_updated_at, now())
        FROM teacher_ai_settings
        WHERE api_key_ciphertext IS NOT NULL AND api_key_ciphertext <> ''
        """
    )
    op.drop_column("teacher_ai_settings", "key_updated_at")
    op.drop_column("teacher_ai_settings", "masked_key")
    op.drop_column("teacher_ai_settings", "api_key_ciphertext")


def downgrade() -> None:
    """Keep only each teacher's first key."""
    op.add_column(
        "teacher_ai_settings", sa.Column("api_key_ciphertext", sa.Text(), nullable=True)
    )
    op.add_column(
        "teacher_ai_settings",
        sa.Column("masked_key", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "teacher_ai_settings",
        sa.Column("key_updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        INSERT INTO teacher_ai_settings
            (user_id, api_key_ciphertext, masked_key, key_updated_at)
        SELECT DISTINCT ON (user_id) user_id, ciphertext, masked_key, created_at
        FROM teacher_api_keys
        ORDER BY user_id, position, id
        ON CONFLICT (user_id) DO UPDATE SET
            api_key_ciphertext = EXCLUDED.api_key_ciphertext,
            masked_key = EXCLUDED.masked_key,
            key_updated_at = EXCLUDED.key_updated_at
        """
    )
    op.drop_index("ix_teacher_api_keys_user_id", table_name="teacher_api_keys")
    op.drop_table("teacher_api_keys")
