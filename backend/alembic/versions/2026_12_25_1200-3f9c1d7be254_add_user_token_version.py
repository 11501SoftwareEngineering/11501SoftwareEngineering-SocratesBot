"""Add users.token_version for access token revocation.

Revision ID: 3f9c1d7be254
Revises: 614a2d7a895e
Create Date: 2026-12-25 12:00:00.000000+08:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3f9c1d7be254"
down_revision: str | Sequence[str] | None = "614a2d7a895e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "token_version")
