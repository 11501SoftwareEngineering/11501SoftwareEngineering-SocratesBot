"""Add a per-course student blacklist to course memberships.

Revision ID: c24a81a8f55d
Revises: b8e39a1547c2
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c24a81a8f55d"
down_revision = "b8e39a1547c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "course_memberships",
        sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "course_memberships",
        sa.Column("blocked_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_course_memberships_blocked_by_users"),
        "course_memberships",
        "users",
        ["blocked_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_course_memberships_blocked_by_users"),
        "course_memberships",
        type_="foreignkey",
    )
    op.drop_column("course_memberships", "blocked_by")
    op.drop_column("course_memberships", "blocked_at")
