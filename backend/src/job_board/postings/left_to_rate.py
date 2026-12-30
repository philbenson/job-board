"""The open postings left to rate for a person, those they pasted the link of set apart.

They are set apart here, before the search and the checks judge anything.
"""

from collections.abc import Sequence
from dataclasses import dataclass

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
    """The postings the person pasted that are to be rated, then those to be judged.

    Each list is newest first. A twin of a pasted posting is in neither, and reads its
    rating afterwards. Of any other job on several boards every posting left is here.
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
