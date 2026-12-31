"""keep the day a person applied or passed

A person may mark a job some days after they applied to it. The day is null where they gave
none, as it is for every mark made before this: ``marked_at`` then stands for it.

Revision ID: a4d92c7e5b18
Revises: a1f49c6e83d2
Create Date: 2026-12-30 23:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4d92c7e5b18"
down_revision: str | Sequence[str] | None = "a1f49c6e83d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lead_marks", sa.Column("happened_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("lead_marks", "happened_on")
