"""take postings from several sources

Until now every posting came from Greenhouse, whose ids are numbers and whose
postings always say when they last changed. Other sources have ids of their own
shape and may not say, so external_id becomes text and source_updated_at may be
null. A posting also gains its pay as the source states it and its workplace,
both null when the source says neither, and a key that two postings of one job
on two boards share. The key is a generated column: PostgreSQL works it out, so
no writer can leave it out of step with the title, company and place it is made
of. A fetch that finds no posting at all is recorded as empty.

The way back fits Greenhouse's postings alone, so it is refused while any other
source's are in the table.

Revision ID: 132170732f5e
Revises: 48bc4265d5af
Create Date: 2026-12-18 16:21:05.540530
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "132170732f5e"
down_revision: str | Sequence[str] | None = "48bc4265d5af"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# As the models had it at this revision: company, title and place, each in lower
# case with the spaces and punctuation between words taken out, and the company
# without endings such as Inc.
BETWEEN_WORDS = (
    r"""[\s!"''()*,\-./:;?\[\\\]^_`{|}~\u00a0\u00ab\u00b7\u00bb\u200b\u2010-\u2027\u2060\ufeff]+"""
)
COMPANY_ENDINGS = (
    r"([\s,.\-_()]+(inc|incorporated|l\.?l\.?c|l\.?l\.?p|ltd|limited|pty|corp|corporation"
    r"|co|company|plc|gmbh))+[\s,.\-_()]*$"
)
JOB_KEY = (
    "regexp_replace("
    f"regexp_replace(lower(coalesce(company_name, board)), '{COMPANY_ENDINGS}', ''), "
    f"'{BETWEEN_WORDS}', '', 'g') || '|' || "
    f"regexp_replace(lower(title), '{BETWEEN_WORDS}', '', 'g') || '|' || "
    f"regexp_replace(lower(coalesce(location, '')), '{BETWEEN_WORDS}', '', 'g')"
)


def upgrade() -> None:
    op.alter_column(
        "postings",
        "external_id",
        existing_type=sa.BigInteger(),
        type_=sa.Text(),
        existing_nullable=False,
        postgresql_using="external_id::text",
    )
    op.alter_column(
        "postings",
        "source_updated_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
    )
    op.add_column("postings", sa.Column("pay_summary", sa.Text(), nullable=True))
    op.add_column("postings", sa.Column("workplace", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_postings_workplace"), "postings", "workplace IN ('remote', 'hybrid', 'on-site')"
    )
    op.add_column(
        "postings",
        sa.Column("job_key", sa.Text(), sa.Computed(JOB_KEY, persisted=True), nullable=False),
    )
    # A hash index, because its entries are of one size, while an ordinary one
    # refuses a key past about 2,700 bytes, and the board's whole fetch with it.
    op.create_index(op.f("ix_postings_job_key"), "postings", ["job_key"], postgresql_using="hash")
    op.drop_constraint(op.f("ck_fetch_runs_outcome"), "fetch_runs", type_="check")
    op.create_check_constraint(
        op.f("ck_fetch_runs_outcome"), "fetch_runs", "outcome IN ('succeeded', 'empty', 'failed')"
    )


def downgrade() -> None:
    others = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM postings WHERE source <> 'greenhouse'"))
        .scalar_one()
    )
    if others:
        raise RuntimeError(
            f"postings from sources other than Greenhouse: {others}. The table before this "
            f"revision holds Greenhouse's alone. Go down to {revision} first, which takes away "
            "the later tables that hold on to a posting; then delete the others' postings, and "
            "the scores that rest on them go with them; then go down again"
        )
    op.drop_constraint(op.f("ck_fetch_runs_outcome"), "fetch_runs", type_="check")
    # An empty board was a success before it had an outcome of its own.
    op.execute("UPDATE fetch_runs SET outcome = 'succeeded' WHERE outcome = 'empty'")
    op.create_check_constraint(
        op.f("ck_fetch_runs_outcome"), "fetch_runs", "outcome IN ('succeeded', 'failed')"
    )
    op.drop_index(op.f("ix_postings_job_key"), table_name="postings")
    op.drop_column("postings", "job_key")
    op.drop_constraint(op.f("ck_postings_workplace"), "postings", type_="check")
    op.drop_column("postings", "workplace")
    op.drop_column("postings", "pay_summary")
    op.alter_column(
        "postings",
        "source_updated_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    op.alter_column(
        "postings",
        "external_id",
        existing_type=sa.Text(),
        type_=sa.BigInteger(),
        existing_nullable=False,
        postgresql_using="external_id::bigint",
    )
