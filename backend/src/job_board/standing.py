"""``/leads/{posting_id}/standing``: whether one lead is marked or starred, as it is now.

The page asks it when a change of its own got no answer, since only this says
whether the change was made.

Invariant: a person is told of their own marks and stars alone. A posting that
is not there, one never rated for them and another person's lead all answer the
same 404, as when they mark one. A mark and a star outlive the rating they were
made on, so either is still answered once that is gone.

Invariant: no mark or undo of theirs is under way when the answer is read. The
read takes the person's turn, as those changes do, so one that reached the
service first is in the answer, however it ended. Two changes can still land
after it: a star, or a star taken away, which takes no turn, and a change that
has not reached the service yet. So "not made" means "not made yet", which is
what the page says when it offers the press again. Pressing again is safe
whichever way it was, since each of these changes made twice is made once.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.duplicates import rating_read, stars_of_job
from job_board.marks.routes import NO_SUCH_LEAD, Mark, PostingId, as_marks_has_it
from job_board.marks.saving import mark_on_job, take_turn
from job_board.models import Person, Posting
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person

router = APIRouter()


class Standing(BaseModel):
    """What the person did about one job, whichever board's posting they did it on."""

    mark: Mark | None = Field(
        description="Their mark on the job, as the list of marks has it. Where two marks came to "
        "cover one job, the one on this posting."
    )
    starred: bool


@router.get(
    "/leads/{posting_id}/standing",
    responses={**SIGN_IN_REQUIRED, 404: {"model": Refused, "description": "No such lead"}},
)
async def read_standing(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Standing:
    """How one of the person's leads stands, once any mark or undo they are making is done."""
    await take_turn(session, person.id)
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
