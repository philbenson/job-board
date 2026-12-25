"""take the pace out of every profile

The profile no longer has this section, and nothing ever acted on what people
saved in it. The rest of each document and its time of change stay as they were,
since the person changed nothing.

Revision ID: d2f6b8c41a97
Revises: a4c81e5b907d
Create Date: 2026-12-24 20:41:52.603118
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d2f6b8c41a97"
down_revision: str | Sequence[str] | None = "a4c81e5b907d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE profiles SET document = document - 'pace' WHERE document ? 'pace'")


def downgrade() -> None:
    """Changes nothing: what was saved is gone."""
