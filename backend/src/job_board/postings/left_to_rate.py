"""The open postings left to rate for a person, those they asked for set apart."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import filterfalse

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Posting
from job_board.postings.duplicates import asked_for_first, still_to_be_rated
from job_board.postings.head import PostingHead
from job_board.postings.pasted import pasted_postings

# Postings with no date of publishing come last. The order is total, so that a batch
# never depends on chance.
NEWEST_FIRST = (
    Posting.first_published_at.desc().nulls_last(),
    Posting.first_seen_at.desc(),
    Posting.id.desc(),
)


@dataclass(frozen=True)
class OpenPosting(PostingHead):
    job_key: str
    source: str
    board: str
    fresh: bool


async def left_to_rate(
    session: AsyncSession, person_id: int
) -> tuple[list[OpenPosting], list[OpenPosting]]:
    """The postings the person asked for that are to be rated, then those to be judged.

    They asked for one by pasting its link, or by adding its job with a text. Once a board
    lists a job that they added, it is the board's posting that they asked for: the other
    gives way to it, and is not left to rate.

    Each list is newest first. A twin of a posting asked for is in neither, and reads its
    rating afterwards. Of any other job on several boards every posting left is here.
    """
    left = [OpenPosting(*row) for row in await _unscored_postings(session, person_id)]
    pasted = await pasted_postings(session, person_id)
    added = await _jobs_added_with_a_text(session, person_id)

    def asked_for(posting: OpenPosting) -> bool:
        return posting.id in pasted or posting.job_key in added

    return asked_for_first(filter(asked_for, left), filterfalse(asked_for, left))


async def _jobs_added_with_a_text(session: AsyncSession, person_id: int) -> frozenset[str]:
    """The keys of the open jobs that the person added and gave the text of."""
    keys = await session.scalars(
        select(Posting.job_key).where(
            Posting.person_id == person_id,
            Posting.closed_at.is_(None),
            Posting.content_html.is_not(None),
        )
    )
    return frozenset(keys)


async def _unscored_postings(
    session: AsyncSession, person_id: int
) -> Sequence[Row[int, str, str, str | None, str | None, str, str, str, bool]]:
    left = still_to_be_rated(person_id)
    rows = await session.execute(
        select(  # in the order of ``OpenPosting``'s fields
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
