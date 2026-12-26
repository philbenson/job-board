"""add why scoring last stopped on a model key

A batch that a spending limit, a rate limit or missing billing stops leaves the
key in use, so nothing told its owner. The reason and the time are kept beside it.

Revision ID: c8d15f7a30b9
Revises: f2a6d8c4b1e7
Create Date: 2026-12-25 22:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8d15f7a30b9"
down_revision: str | Sequence[str] | None = "f2a6d8c4b1e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("model_keys", sa.Column("scoring_stopped", sa.Text(), nullable=True))
    op.add_column(
        "model_keys", sa.Column("scoring_stopped_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_model_keys_scoring_stopped_is_known"),
        "model_keys",
        "scoring_stopped IN ('spend-limit', 'rate-limited', 'billing-or-country')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_model_keys_scoring_stopped_is_known"), "model_keys")
    op.drop_column("model_keys", "scoring_stopped_at")
    op.drop_column("model_keys", "scoring_stopped")
