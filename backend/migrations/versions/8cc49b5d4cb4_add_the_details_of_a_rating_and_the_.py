"""add the details of a rating and the weights of the leads

A rating gains its fit out of 100, what matches and what is missing, the pay to
ask for, the pay the posting states, where the work is done and the days in the
office. All may be null, and the ratings already made hold none. The weights
are how much each part of a lead's rank counts, one row for each person who
changed them.

Revision ID: 8cc49b5d4cb4
Revises: 50c620da5598
Create Date: 2026-12-18 16:19:58.140635
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8cc49b5d4cb4"
down_revision: str | Sequence[str] | None = "50c620da5598"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


DETAILS = (
    ("fit", sa.SmallInteger()),
    ("matches", postgresql.ARRAY(sa.Text())),
    ("gaps", postgresql.ARRAY(sa.Text())),
    ("pay_ask", sa.Integer()),
    ("posted_pay_low", sa.Integer()),
    ("posted_pay_high", sa.Integer()),
    ("workplace", sa.Text()),
    ("office_days", sa.SmallInteger()),
)
CHECKS = (
    ("fit_out_of_100", "fit BETWEEN 0 AND 100"),
    (
        "few_matches_and_gaps",
        "cardinality(matches) <= 5 AND array_position(matches, NULL) IS NULL "
        "AND cardinality(gaps) <= 5 AND array_position(gaps, NULL) IS NULL",
    ),
    (
        "pay_within_the_limit",
        "pay_ask BETWEEN 1 AND 10000000 AND posted_pay_low BETWEEN 1 AND 10000000 "
        "AND posted_pay_high BETWEEN 1 AND 10000000",
    ),
    ("posted_pay_in_order", "posted_pay_low <= posted_pay_high"),
    ("workplace", "workplace IN ('remote', 'hybrid', 'on-site')"),
    ("office_days_in_a_week", "office_days BETWEEN 1 AND 5"),
    (
        "details_only_when_scored",
        "outcome = 'scored' OR num_nonnulls(fit, matches, gaps, pay_ask, posted_pay_low, "
        "posted_pay_high, workplace, office_days) = 0",
    ),
)


def upgrade() -> None:
    for name, kind in DETAILS:
        op.add_column("scores", sa.Column(name, kind, nullable=True))
    for name, rule in CHECKS:
        op.create_check_constraint(op.f(f"ck_scores_{name}"), "scores", rule)
    op.create_table(
        "lead_weights",
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("fit", sa.SmallInteger(), nullable=False),
        sa.Column("newness", sa.SmallInteger(), nullable=False),
        sa.Column("pay", sa.SmallInteger(), nullable=False),
        sa.Column("place", sa.SmallInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "fit BETWEEN 0 AND 100 AND newness BETWEEN 0 AND 100 "
            "AND pay BETWEEN 0 AND 100 AND place BETWEEN 0 AND 100",
            name=op.f("ck_lead_weights_each_from_0_to_100"),
        ),
        sa.CheckConstraint(
            "fit + newness + pay + place > 0", name=op.f("ck_lead_weights_not_all_zero")
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_lead_weights_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("person_id", name=op.f("pk_lead_weights")),
    )


def downgrade() -> None:
    op.drop_table("lead_weights")
    for name, _ in reversed(CHECKS):
        op.drop_constraint(op.f(f"ck_scores_{name}"), "scores", type_="check")
    for name, _ in reversed(DETAILS):
        op.drop_column("scores", name)
