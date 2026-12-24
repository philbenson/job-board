"""add the lead writings table

What a model wrote about one of a person's leads because they asked, one row for
each time they did. Its text stays while it is the last one written of its kind
about that job; the rest of a row is kept a day.

Revision ID: 5e92c4d81f3a
Revises: b7d3f0a6914e
Create Date: 2026-12-24 12:16:28.830070
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5e92c4d81f3a"
down_revision: str | Sequence[str] | None = "b7d3f0a6914e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


FAILURE_IS_KNOWN = (
    "failure IN ('timed-out', 'connection-error', 'rejected', 'not-permitted', "
    "'model-not-found', 'no-credit', 'rate-limited', 'server-error', 'refused', "
    "'cut-off', 'declined', 'empty-reply', 'not-sealed-here', 'unopenable', "
    "'key-gone', 'interrupted', 'unexpected')"
)


def upgrade() -> None:
    op.create_table(
        "lead_writings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "asked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("document", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.CheckConstraint("kind IN ('brief')", name=op.f("ck_lead_writings_kind_is_known")),
        sa.CheckConstraint(FAILURE_IS_KNOWN, name=op.f("ck_lead_writings_failure_is_known")),
        sa.CheckConstraint(
            "num_nonnulls(document, failure) = 0 "
            "OR (finished_at IS NOT NULL AND num_nonnulls(document, failure) = 1)",
            name=op.f("ck_lead_writings_ends_once"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_lead_writings_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"], ["postings.id"], name=op.f("fk_lead_writings_posting_id_postings")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lead_writings")),
    )
    op.create_index(
        "ix_lead_writings_person_id_kind_asked_at",
        "lead_writings",
        ["person_id", "kind", "asked_at"],
    )


def downgrade() -> None:
    op.drop_table("lead_writings")
