"""add the model usage table

How many requests were made on a person's own model key in a day, for each
purpose and model, and how many tokens they came to. Counts alone.

Revision ID: 40d0384a9d82
Revises: 305fb66eb966
Create Date: 2026-12-24 07:03:35.667057
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "40d0384a9d82"
down_revision: str | Sequence[str] | None = "305fb66eb966"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_usage",
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("calls", sa.BigInteger(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_write_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('scoring', 'interview')", name=op.f("ck_model_usage_purpose_is_known")
        ),
        sa.CheckConstraint(
            "calls >= 0 AND input_tokens >= 0 AND cache_read_tokens >= 0 "
            "AND cache_write_tokens >= 0 AND output_tokens >= 0",
            name=op.f("ck_model_usage_none_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_model_usage_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "person_id", "day", "purpose", "model", name=op.f("pk_model_usage")
        ),
    )


def downgrade() -> None:
    op.drop_table("model_usage")
