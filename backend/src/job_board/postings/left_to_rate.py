"""The open postings left to rate for a person, those they pasted the link of set apart.

Invariant: the pasted are set apart here, before anything judges a posting. Their twins on
other boards are in neither list, and read their rating afterwards.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Posting
from job_board.postings.duplicates import asked_for_first, still_to_be_rated
from job_board.postings.head import PostingHead
from job_board.postings.pasted import pasted_postings

# Newest by when the source first published them; postings without that date come after
# every dated one. Ties fall to the newest first seen, then the highest id, so the order
# is total and a batch never depends on chance.
NEWEST_FIRST = (
    Posting.first_published_at.desc().nulls_last(),
    Posting.first_seen_at.desc(),
    Posting.id.desc(),
)


@dataclass(frozen=True)
class OpenPosting(PostingHead):
    """A posting still to be rated: what the checks read, then what the choice of a board does."""

    job_key: str
    source: str
    board: str
    fresh: bool


async def left_to_rate(
    session: AsyncSession, person_id: int
) -> tuple[list[OpenPosting], list[OpenPosting]]:
    """The postings the person pasted that are to be rated, then those to be judged.

    Between them, every open posting left to rate for the person but the twins
    of the pasted ones. ``still_to_be_rated`` says which are left; this reads
    them and sets the pasted ones apart. Each list is newest first.
    """
    left = [OpenPosting(*row) for row in await _unscored_postings(session, person_id)]
    named = await pasted_postings(session, person_id)
    return asked_for_first(
        (head for head in left if head.id in named),
        (head for head in left if head.id not in named),
    )


async def _unscored_postings(
    session: AsyncSession, person_id: int
) -> Sequence[Row[int, str, str, str | None, str | None, str, str, str, bool]]:
    """Every open posting left to rate for this person, newest first, without its description.

    Each comes with the four values ``job_board.postings.duplicates.one_board_each``
    reads: of a job listed on several boards, every posting left is here.
    """
    left = still_to_be_rated(person_id)
    rows = await session.execute(
        select(
            Posting.id,
            Posting.title,
            Posting.company,
            Posting.location,
            Posting.workplace,
            left.c.job_key,
            left.c.source,
            left.c.board,
            left.c.fresh,
        )
        .join(left, left.c.posting_id == Posting.id)
        .order_by(*NEWEST_FIRST)
    )
    return rows.all()
