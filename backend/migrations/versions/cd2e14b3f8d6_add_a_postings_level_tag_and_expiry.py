"""add a posting's level tag and expiry

Some sources tag a posting with a level of their own and say when it expires.
Both are null for every posting already stored, whose sources say neither.

Revision ID: cd2e14b3f8d6
Revises: 8db59b0c9a4c
Create Date: 2026-12-18 17:19:25.014170
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "cd2e14b3f8d6"
down_revision: str | Sequence[str] | None = "8db59b0c9a4c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("postings", sa.Column("source_level", sa.Text(), nullable=True))
    op.add_column("postings", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("postings", "expires_at")
    op.drop_column("postings", "source_level")
