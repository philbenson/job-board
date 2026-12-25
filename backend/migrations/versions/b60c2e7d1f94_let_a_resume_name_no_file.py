"""let a resume name no file

A resume's file is no longer kept, so nothing reads or writes the name it had in
the resume store. This is the first of two steps: the version of the service that
runs while this is applied still writes the name, so the column stays, and may
now be empty. A later release drops it.

Revision ID: b60c2e7d1f94
Revises: 8c3e5a90f2b7
Create Date: 2026-12-25 14:20:37.418265
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b60c2e7d1f94"
down_revision: str | Sequence[str] | None = "8c3e5a90f2b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("resumes", "object_key", nullable=True)


def downgrade() -> None:
    """Names a file for each resume that has none, by the earlier version's own rule.

    There is no such file. That version only ever deletes by the name, and a store
    answers alike when nothing is there.
    """
    op.execute(
        "UPDATE resumes SET object_key = 'resumes/' || person_id || '.pdf' WHERE object_key IS NULL"
    )
    op.alter_column("resumes", "object_key", nullable=False)
