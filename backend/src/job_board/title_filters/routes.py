"""The filters' routes: a person's own words, what a change would do, and what was dropped.

Invariant: a person sees and changes only what is theirs. Every read and write
names the signed-in person, and a preview reads the postings open to them that
have no rating of theirs.

A dropped posting is recorded as the last scoring run found it (see
``job_board.scoring.selection``), so a list just saved shows there after the
next run. The preview judges the open titles when asked, one preview at a time
(see ``preview_turns``), and records nothing.
"""

from collections.abc import Sequence
from functools import partial
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.models import DroppedPosting, Person, Posting
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person
from job_board.profiles import read_profile
from job_board.scoring.selection import drops_among, open_heads
from job_board.title_filters.checks import Drop, DropKind, PostingHead, Seeker
from job_board.title_filters.own_words import FilterWords, save_words, stored_words
from job_board.title_filters.preview_turns import PreviewBusy, PreviewTurns

MAX_PREVIEWED = 50  # of each kind of change: enough to see what a word does
MAX_DROPPED = 100  # as many as a page of leads

CHECKING_BUSY = "Too many lists are being checked; try again in a moment"


class FilteredPosting(BaseModel):
    """One open posting, and what about its title drops it."""

    posting_id: int
    title: str
    company: str  # the posting's company, or its board's token when the source names none
    url: str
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


class FilterPreview(BaseModel):
    """What saving a list would change, against the list saved now."""

    drops: FilteredPostings = Field(description="Kept now; the new list would drop them.")
    lets_back: FilteredPostings = Field(
        description="Dropped now, for the reason given; the new list would keep them."
    )


SignedIn = Annotated[Person, Depends(current_person)]
Database = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()


@router.get("/filters/words", responses=SIGN_IN_REQUIRED)
async def read_filter_words(person: SignedIn, session: Database) -> FilterWords:
    """The words the signed-in person has ruled out; none before their first save."""
    return FilterWords(words=list(await stored_words(session, person.id)))


@router.put("/filters/words", responses=SIGN_IN_REQUIRED)
async def save_filter_words(body: FilterWords, person: SignedIn, session: Database) -> FilterWords:
    """Replaces the list, and answers it as stored. It takes effect at the next scoring run."""
    await save_words(session, person.id, body.words)
    await session.commit()
    return body


def compared(
    now: Seeker, proposed: Seeker, heads: Sequence[PostingHead]
) -> tuple[dict[int, Drop], dict[int, Drop]]:
    """What ``proposed`` drops that ``now`` keeps, then what it keeps that ``now`` drops."""
    before, after = drops_among(now, heads), drops_among(proposed, heads)
    return (
        {posting_id: drop for posting_id, drop in after.items() if posting_id not in before},
        {posting_id: drop for posting_id, drop in before.items() if posting_id not in after},
    )


async def _first(session: AsyncSession, drops: dict[int, Drop]) -> FilteredPostings:
    """The first MAX_PREVIEWED of ``drops``, in the order given, and their number."""
    shown = list(drops)[:MAX_PREVIEWED]
    rows = await session.execute(
        select(
            Posting.id,
            Posting.title,
            func.coalesce(Posting.company_name, Posting.board).label("company"),
            Posting.url,
        ).where(Posting.id.in_(shown))
    )
    found = {row.id: row for row in rows}
    return FilteredPostings(
        postings=[
            FilteredPosting(
                posting_id=posting_id,
                title=found[posting_id].title,
                company=found[posting_id].company,
                url=found[posting_id].url,
                kind=drops[posting_id].kind,
                word=drops[posting_id].word,
            )
            for posting_id in shown
            if posting_id in found
        ],
        total=len(drops),
    )


@router.post(
    "/filters/words/preview",
    responses={
        **SIGN_IN_REQUIRED,
        503: {"model": Refused, "description": "Too many lists are being checked at once"},
    },
)
async def preview_filter_words(
    request: Request, body: FilterWords, person: SignedIn, session: Database
) -> FilterPreview:
    """What saving this list would drop and let back among the person's open, unrated postings."""
    profile = await read_profile(person, session)
    now = Seeker(profile, await stored_words(session, person.id))
    heads = await open_heads(session, person.id)
    # Judging every title twice takes most of a second at 10,000 of them: long
    # enough to hold neither a database connection, while it waits for its turn
    # too, nor the other requests.
    person_id = person.id
    await session.close()
    turns: PreviewTurns = request.app.state.preview_turns
    judge = partial(compared, now, Seeker(profile, tuple(body.words)), heads)
    try:
        drops, lets_back = await turns.judged(person_id, judge)
    except PreviewBusy:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=CHECKING_BUSY
        ) from None
    return FilterPreview(
        drops=await _first(session, drops), lets_back=await _first(session, lets_back)
    )


def dropped_statement(person_id: int) -> Select[*tuple[Any, ...]]:
    """The newest MAX_DROPPED of the person's drops, each row carrying the count of all."""
    # One statement for the page and the count, so the two always agree.
    return (
        select(
            Posting.id.label("posting_id"),
            Posting.title,
            func.coalesce(Posting.company_name, Posting.board).label("company"),
            Posting.url,
            DroppedPosting.kind,
            DroppedPosting.word,
            func.count().over().label("total"),
        )
        .join(DroppedPosting, DroppedPosting.posting_id == Posting.id)
        .where(DroppedPosting.person_id == person_id, Posting.closed_at.is_(None))
        # One run drops many at once, so those follow the order scoring reads.
        .order_by(
            DroppedPosting.dropped_at.desc(),
            Posting.first_published_at.desc().nulls_last(),
            Posting.first_seen_at.desc(),
            Posting.id.desc(),
        )
        .limit(MAX_DROPPED)
    )


@router.get("/filters/dropped", responses=SIGN_IN_REQUIRED)
async def read_dropped_postings(person: SignedIn, session: Database) -> FilteredPostings:
    """The open postings the last scoring run dropped for the person, newest drop first."""
    found = (await session.execute(dropped_statement(person.id))).all()
    return FilteredPostings(
        postings=[FilteredPosting.model_validate(row, from_attributes=True) for row in found],
        total=found[0].total if found else 0,
    )
