"""The open postings left to rate for a person, those they asked for set apart."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Row, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from job_board.models import Posting, Score
from job_board.postings.duplicates import (
    NEWEST_FIRST,
    asked_for_first,
    first_of_each_job,
    still_to_be_rated,
)
from job_board.postings.head import PostingHead
from job_board.postings.pasted import pasted_postings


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

    They asked for one by pasting its link, or by adding its job with a text. When a board's
    posting is left to rate for a job that they added, it is that one they asked for, since the
    other gives way to it. Of several with those words they asked for one, the newest, and only
    while the job has no rating: the rest are to be judged, as any other is.

    Each list is newest first. A twin of a posting asked for is in neither, and reads its
    rating afterwards. Of any other job on several boards every posting left is here.
    """
    left = [OpenPosting(*row) for row in await _unscored_postings(session, person_id)]
    pasted = await pasted_postings(session, person_id)
    linked = {one.job_key for one in left if one.id in pasted}
    by_words = await _jobs_added_and_not_rated(session, person_id) - linked
    first = first_of_each_job(one for one in left if one.job_key in by_words)
    asked_for = pasted | {one.id for one in first.values()}
    return asked_for_first(
        (one for one in left if one.id in asked_for),
        (one for one in left if one.id not in asked_for),
    )


async def is_left_to_rate(session: AsyncSession, person_id: int, posting_id: int) -> bool:
    """Whether this posting is still among those that ``left_to_rate`` finds.

    It reads every rating of the person, as finding them all does: 35 ms with 10,000 of them.
    """
    left = still_to_be_rated(person_id)
    found = await session.scalar(select(exists().where(left.c.posting_id == posting_id)))
    return bool(found)


async def _jobs_added_and_not_rated(session: AsyncSession, person_id: int) -> frozenset[str]:
    """The keys of the open jobs that the person added with a text and has no rating of.

    A rating of a posting that has closed is not looked at: a board can have listed the job
    again since, and that posting would read no rating but its own.
    """
    rated = aliased(Posting)
    has_a_rating = exists().where(
        rated.job_key == Posting.job_key,
        rated.closed_at.is_(None),
        Score.posting_id == rated.id,
        Score.person_id == person_id,
        Score.outcome == "scored",
    )
    keys = await session.scalars(
        select(Posting.job_key).where(
            Posting.person_id == person_id,
            Posting.closed_at.is_(None),
            Posting.content_html.is_not(None),
            ~has_a_rating.correlate(Posting),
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
