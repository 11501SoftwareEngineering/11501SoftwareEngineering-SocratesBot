"""Let a teacher's default model be any model that passed the test.

Revision ID: 7c2e9b40d1fa
Revises: 3f8a1c6d92be
Create Date: 2026-12-28 15:00:00.000000+08:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c2e9b40d1fa"
down_revision: str | Sequence[str] | None = "3f8a1c6d92be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FOREIGN_KEY = "fk_teacher_ai_settings_default_model_id_inquiry_models"


def upgrade() -> None:
    """Saved defaults are kept; only a new choice needs a test."""
    op.drop_constraint(op.f(_FOREIGN_KEY), "teacher_ai_settings", type_="foreignkey")
    op.add_column(
        "teacher_ai_settings", sa.Column("tested_model_id", sa.Text(), nullable=True)
    )


def downgrade() -> None:
    """Defaults outside the catalog go back to the server default."""
    op.drop_column("teacher_ai_settings", "tested_model_id")
    op.execute(
        """
        UPDATE teacher_ai_settings SET default_model_id = NULL
        WHERE default_model_id NOT IN (SELECT model_id FROM inquiry_models)
        """
    )
    op.create_foreign_key(
        op.f(_FOREIGN_KEY),
        "teacher_ai_settings",
        "inquiry_models",
        ["default_model_id"],
        ["model_id"],
    )
