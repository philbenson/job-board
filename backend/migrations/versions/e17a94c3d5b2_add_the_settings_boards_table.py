"""add the settings boards table

The boards the fetcher's settings name, whose jobs can reach everybody. The jobs
of a board that only pasted links brought in reach the people who linked it.

The fetcher keeps the table, and one that does not know of it can go on running
for days after this revision. So the table is filled here, or nobody would have
a lead until a newer fetcher ran. Each board ever read is put in, unless links
may be all that brought it in. One of three things tells that they are not:

- no link ever named it
- it was read before the first link to it was pasted
- no link names it now, and it was still read a day after the last one went

A link of someone who deleted their data has left only the day it went, in
``left_boards``, so nothing is read before the first link when there was one.

Revision ID: e17a94c3d5b2
Revises: b60c2e7d1f94
Create Date: 2026-12-25 15:20:41.318205
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e17a94c3d5b2"
down_revision: str | Sequence[str] | None = "b60c2e7d1f94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "settings_boards",
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("board", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("source", "board", name=op.f("pk_settings_boards")),
    )
    op.execute("""
        INSERT INTO settings_boards (source, board)
        SELECT known.source, known.board
        FROM (SELECT source, board FROM postings
              UNION SELECT source, board FROM fetch_runs) AS known
        LEFT JOIN (SELECT source, board, min(pasted_at) AS first_pasted,
                          max(removed_at) AS last_removed, bool_or(removed_at IS NULL) AS live
                   FROM pasted_links GROUP BY source, board) AS link
          ON link.source = known.source AND link.board = known.board
        LEFT JOIN left_boards AS gone
          ON gone.source = known.source AND gone.board = known.board
        WHERE (link.source IS NULL AND gone.source IS NULL)
           OR (gone.source IS NULL
               AND EXISTS (SELECT FROM fetch_runs AS attempt
                           WHERE attempt.source = known.source AND attempt.board = known.board
                             AND attempt.started_at < link.first_pasted))
           OR (link.live IS NOT TRUE
               AND EXISTS (SELECT FROM fetch_runs AS reading
                           WHERE reading.source = known.source AND reading.board = known.board
                             AND reading.outcome <> 'failed'
                             AND reading.started_at
                                 > greatest(link.last_removed, gone.left_at) + interval '1 day'))
    """)


def downgrade() -> None:
    op.drop_table("settings_boards")
