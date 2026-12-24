"""add the left boards table

The boards that links of people who deleted their data named, and the day the
last of those links went. No row says whose they were.

Revision ID: 305fb66eb966
Revises: 7ad665a61376
Create Date: 2026-12-24 05:27:29.708624
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "305fb66eb966"
down_revision: str | Sequence[str] | None = "7ad665a61376"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "left_boards",
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("board", sa.Text(), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("source", "board", name=op.f("pk_left_boards")),
    )


def downgrade() -> None:
    op.drop_table("left_boards")
