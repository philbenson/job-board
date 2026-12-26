"""keep whether a resume's text was corrected

Whether the person has changed or typed any of the text kept beside their resume,
so that the page can ask before it goes with a removal or a new upload. No one
knows it of a text checked before this revision, so each counts as corrected:
a question too many loses nothing.

Revision ID: a4e7c20b95d3
Revises: c8d15f7a30b9
Create Date: 2026-12-26 01:31:30.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4e7c20b95d3"
down_revision: str | Sequence[str] | None = "c8d15f7a30b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column("text_corrected", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("UPDATE resumes SET text_corrected = true WHERE text_checked_at IS NOT NULL")


def downgrade() -> None:
    op.drop_column("resumes", "text_corrected")
