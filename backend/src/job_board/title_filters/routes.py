"""The filters' routes: a person's own words, what a change would do, and what was dropped.

Invariant: a person sees and changes only what is theirs. Every read and write
names the signed-in person, and a preview reads the postings open to them that
have no rating of theirs, and of those judges the ones inside their search, as a
scoring run does.

A dropped posting is recorded as the last scoring run found it (see
``job_board.title_filters.dropped``), so a list just saved shows there after the
next run. The preview judges the open titles when asked, one preview at a time
(see ``preview_turns``), and records nothing.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Person
from job_board.postings.left_to_rate import left_to_rate
from job_board.profiles.profile import profile_of
from job_board.title_filters.checks import Drop, Seeker
from job_board.title_filters.preview import (
    MAX_DROPPED,
    FilteredPosting,
    FilteredPostings,
    compared,
    dropped_statement,
    newest_of,
)
from job_board.title_filters.preview_turns import PreviewBusy, PreviewTurns
from job_board.title_filters.ruled_out_words import FilterWords, save_words, stored_words
from job_board.title_filters.search_and_checks import within_search
from job_board.web.recognized_refusals import CHECKING_BUSY, TitleCheckBusy
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person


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
    profile = await profile_of(session, person.id)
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
        drops=await newest_of(session, person_id, drops),
        lets_back=await newest_of(session, person_id, lets_back),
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
