"""The filters' routes: a person's own words, what a change would do, and what was dropped.

Invariant: a person sees and changes only what is theirs. Every read and write
names the signed-in person, and a preview reads the postings open to them that
have no rating of theirs, and of those judges the ones inside their search, as a
scoring run does.

A dropped posting is recorded as the last scoring run found it (see
``job_board.title_filters.dropped``), so a list just saved shows there after the
next run. The preview judges the open titles when asked, one preview at a time
(see ``preview_turns``), and records nothing.

Invariant: a job dropped on several boards is one posting in every list here
and in its total, the one ``job_board.postings.duplicates`` picks. A job one board's
title drops and another's does not is rated by the other, and stays listed as
dropped until the run after that rating.
"""

from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Select, and_, any_, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import DroppedPosting, Person, Posting
from job_board.postings.duplicates import shown_among
from job_board.postings.head import PostingHead
from job_board.postings.left_to_rate import left_to_rate
from job_board.profiles import read_profile
from job_board.table_codes import DropKind
from job_board.title_filters.checks import Drop, Seeker
from job_board.title_filters.own_words import FilterWords, save_words, stored_words
from job_board.title_filters.preview_turns import PreviewBusy, PreviewTurns
from job_board.title_filters.search_and_checks import drops_among, within_search
from job_board.web.recognized_refusals import CHECKING_BUSY, TitleCheckBusy
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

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


async def _first(session: AsyncSession, person_id: int, drops: dict[int, Drop]) -> FilteredPostings:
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


@router.post(
    "/filters/words/preview",
    responses={
        **SIGN_IN_REQUIRED,
        503: {
            "model": TitleCheckBusy,
            "description": "The person has a check running, or too many people do",
        },
    },
)
async def preview_filter_words(
    request: Request, body: FilterWords, person: SignedIn, session: Database
) -> FilterPreview:
    """What saving this list would drop and let back, of the open postings still to be rated.

    Only postings inside the person's search count: the rest are never scored.
    Those they pasted do not: no list keeps them out.
    """
    profile = await read_profile(person, session)
    now = Seeker(profile, await stored_words(session, person.id))
    _, heads = await left_to_rate(session, person.id)
    # Searching every title and judging it twice takes half a second or more at
    # 10,000 of them: long enough to hold neither a database connection, while
    # it waits for its turn too, nor the other requests.
    person_id = person.id
    await session.close()
    turns: PreviewTurns = request.app.state.preview_turns

    def judge() -> tuple[dict[int, Drop], dict[int, Drop]]:
        inside, _ = within_search(profile, heads)
        return compared(now, Seeker(profile, tuple(body.words)), inside)

    try:
        drops, lets_back = await turns.judged(person_id, judge)
    except PreviewBusy:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=CHECKING_BUSY
        ) from None
    return FilterPreview(
        drops=await _first(session, person_id, drops),
        lets_back=await _first(session, person_id, lets_back),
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


@router.get(
    "/filters/dropped",
    responses=SIGN_IN_REQUIRED,
    # The page says it: only the newest are listed when there are more.
    openapi_extra={"x-most-listed": MAX_DROPPED},
)
async def read_dropped_postings(person: SignedIn, session: Database) -> FilteredPostings:
    """The open postings the last scoring run dropped for the person, newest drop first."""
    found = (await session.execute(dropped_statement(person.id))).all()
    return FilteredPostings(
        postings=[FilteredPosting.model_validate(row, from_attributes=True) for row in found],
        total=found[0].total if found else 0,
    )
