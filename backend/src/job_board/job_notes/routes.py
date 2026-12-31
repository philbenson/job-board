"""``/leads/{posting_id}/note``: what the signed-in person keeps beside a job, read and written.

Invariant: a person reads and writes their own notes alone, on what is theirs to act on. A
posting that is not there, one never rated for them and a job that another person added all
answer the same 404.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_notes.keeping import note_on_job, write_note
from job_board.job_notes.note import JobNote
from job_board.models import Person
from job_board.web.posting_id import PostingId
from job_board.web.recognized_refusals import NO_SUCH_LEAD, LeadNotThere
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

router = APIRouter()

REFUSALS: dict[int | str, dict[str, Any]] = {
    **SIGN_IN_REQUIRED,
    404: {"model": LeadNotThere, "description": "No such lead"},
}


def _or_not_there(note: JobNote | None) -> JobNote:
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    return note


@router.get("/leads/{posting_id}/note", responses=REFUSALS)
async def read_job_note(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JobNote:
    """What the person keeps beside a job, whichever board's posting they wrote it on."""
    return _or_not_there(await note_on_job(session, person.id, posting_id))


@router.put("/leads/{posting_id}/note", responses=REFUSALS)
async def write_job_note(
    posting_id: PostingId,
    note: JobNote,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JobNote:
    """Put this in the place of all that the person keeps beside a job, and answer what is there.

    Every part is sent, null for one that they keep nothing of. With all of them null the note
    goes.
    """
    return _or_not_there(await write_note(session, person.id, posting_id, note))
