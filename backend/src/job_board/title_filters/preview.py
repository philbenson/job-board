"""What a change to a person's words would drop and let back, and the list of what is dropped now.

Invariant: a job dropped on several boards is one posting in every list here
and in its total, the one ``job_board.postings.duplicates`` picks. A job one board's
title drops and another's does not is rated by the other, and stays listed as
dropped until the run after that rating.
"""

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Select, and_, any_, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import DroppedPosting, Posting
from job_board.postings.duplicates import shown_among
from job_board.postings.head import PostingHead
from job_board.table_codes import DropKind
from job_board.title_filters.checks import Drop, Seeker
from job_board.title_filters.search_and_checks import drops_among

MAX_PREVIEWED = 50  # of each kind of change: enough to see what a word does
MAX_DROPPED = 100  # as many as a page of leads


class FilteredPosting(BaseModel):
    """One open posting, and what about its title drops it."""

    posting_id: int
    title: str
    company: str  # the posting's company, or its board's name when the source names none
    url: str
    source: str  # where the posting was read, such as "jobicy", which asks to be named beside it
    kind: DropKind = Field(
        description=(
            "What dropped it: a word on the person's list, a level below the one they want, or a"
            " programming language that is not in their skills."
        )
    )
    word: str = Field(description="The word, level or language that did it.")


class FilteredPostings(BaseModel):
    """The first of some filtered postings, and how many there are in all."""

    postings: list[FilteredPosting]
    total: int


def compared(
    now: Seeker, proposed: Seeker, heads: Sequence[PostingHead]
) -> tuple[dict[int, Drop], dict[int, Drop]]:
    """What ``proposed`` drops that ``now`` keeps, then what it keeps that ``now`` drops."""
    before, after = drops_among(now, heads), drops_among(proposed, heads)
    return (
        {posting_id: drop for posting_id, drop in after.items() if posting_id not in before},
        {posting_id: drop for posting_id, drop in before.items() if posting_id not in after},
    )


# The order scoring reads open postings in.
_NEWEST_FIRST = (
    Posting.first_published_at.desc().nulls_last(),
    Posting.first_seen_at.desc(),
    Posting.id.desc(),
)


def _each_job_once(postings: Select[int], person_id: int) -> Select[int, str, str, str, str, int]:
    """What to show the person of these open postings, each row carrying the count of all shown."""
    # One statement for the rows and the count, so the two always agree.
    shown = shown_among(postings, person_id)
    return select(
        Posting.id.label("posting_id"),
        Posting.title,
        Posting.company,
        Posting.url,
        Posting.source,
        func.count().over().label("total"),
    ).join(shown, shown.c.posting_id == Posting.id)


async def newest_of(
    session: AsyncSession, person_id: int, drops: dict[int, Drop]
) -> FilteredPostings:
    """The newest MAX_PREVIEWED of the jobs ``drops`` names, and how many there are."""
    # One array, so no number of drops passes PostgreSQL's limit on parameters.
    named = select(Posting.id).where(Posting.id == any_(literal(list(drops), ARRAY(BigInteger))))
    statement = _each_job_once(named, person_id).order_by(*_NEWEST_FIRST).limit(MAX_PREVIEWED)
    found = (await session.execute(statement)).all()
    return FilteredPostings(
        postings=[
            FilteredPosting(
                posting_id=row.posting_id,
                title=row.title,
                company=row.company,
                url=row.url,
                source=row.source,
                kind=drops[row.posting_id].kind,
                word=drops[row.posting_id].word,
            )
            for row in found
        ],
        total=found[0].total if found else 0,
    )


def dropped_statement(person_id: int) -> Select[*tuple[Any, ...]]:
    """The newest MAX_DROPPED of the person's drops, each row carrying the count of all."""
    mine = DroppedPosting.person_id == person_id
    still_open = (
        select(Posting.id)
        .join(DroppedPosting, DroppedPosting.posting_id == Posting.id)
        .where(mine, Posting.closed_at.is_(None))
    )
    return (
        _each_job_once(still_open, person_id)
        .add_columns(DroppedPosting.kind, DroppedPosting.word)
        .join(DroppedPosting, and_(DroppedPosting.posting_id == Posting.id, mine))
        # One run drops many at once, so those follow the order scoring reads.
        .order_by(DroppedPosting.dropped_at.desc(), *_NEWEST_FIRST)
        .limit(MAX_DROPPED)
    )
