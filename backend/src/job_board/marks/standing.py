"""``/leads/{posting_id}/standing``: whether one lead is marked or starred, as it is now.

The page asks it when a mark, an undo or a star got no answer, since only this
says whether the change was made. It also asks when a mark or an undo was
refused because the job holds another mark, to show the one there is now.

Invariant: a person is told of their own marks and stars alone. A posting that
is not there, one never rated for them and another person's lead all answer the
same 404, as when they mark one. A mark and a star outlive the rating they were
made on, so either is still answered once that is gone.

Invariant: no mark or undo of theirs is under way when the answer is read. The
read takes the person's turn, as those changes do, so one that took it first is
in the answer, however it ended. The order is that in which they take the turn,
not that in which they arrive, so two kinds of change can still land after the
answer: a star, or a star taken away, which takes no turn, and a mark or an undo
that has not taken its turn yet, whether it is still on its way or has arrived
and is having its sign-in checked or waiting for a connection. So "not made"
means "not made yet", which is what the page says when it offers the press again.

Pressing again is safe whichever way it was: each of these changes made twice in
a row is made once. That holds only with nothing between the two. A mark held up
on its way, pressed again, saved and then undone is made again when the first
press arrives at last.

The wait for the turn has a limit, as each one holds a database connection that
others need, and the page stops listening after five seconds.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import LockNotAvailable
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks.reading import Mark, as_marks_has_it
from job_board.marks.saving import mark_on_job
from job_board.models import Person, Posting
from job_board.person_row import take_turn
from job_board.postings.duplicates import rating_read, stars_of_job
from job_board.web.posting_id import PostingId
from job_board.web.recognized_refusals import NO_SUCH_LEAD, LeadNotThere
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person

LONGEST_WAIT_SECONDS = 4.0
STILL_CHANGING = "Another change of yours is still being made; try again in a moment."

router = APIRouter()


class Standing(BaseModel):
    """What the person did about one job, whichever board's posting they did it on."""

    mark: Mark | None = Field(
        description="Their mark on the job, as the list of marks has it. Where two marks came to "
        "cover one job, the one on this posting."
    )
    starred: bool


async def _took_turn(session: AsyncSession, person_id: int) -> bool:
    """Whether their turn came in time; if not, nothing more can be read in the transaction.

    The limit is the transaction's own, so the connection's next user has none.
    """
    limit = f"{round(LONGEST_WAIT_SECONDS * 1000)}ms"
    await session.execute(select(func.set_config("lock_timeout", limit, True)))
    try:
        await take_turn(session, person_id)
    except OperationalError as error:
        if isinstance(error.orig, LockNotAvailable):
            return False
        raise
    return True


@router.get(
    "/leads/{posting_id}/standing",
    responses={
        **SIGN_IN_REQUIRED,
        404: {"model": LeadNotThere, "description": "No such lead"},
        503: {"model": Refused, "description": "Another change of theirs is still being made"},
    },
)
async def read_standing(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Standing:
    """How one of the person's leads stands, once any mark or undo they are making is done."""
    if not await _took_turn(session, person.id):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=STILL_CHANGING)
    mark = await mark_on_job(session, person.id, posting_id)
    found = (
        await session.execute(
            select(
                stars_of_job(person.id, Posting.job_key).correlate(Posting).exists(),
                rating_read(Posting, person.id),
            ).where(Posting.id == posting_id)
        )
    ).one_or_none()
    starred, rated = (False, None) if found is None else found
    if mark is None and not starred and rated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    return Standing(
        mark=None if mark is None else await as_marks_has_it(session, mark), starred=starred
    )
