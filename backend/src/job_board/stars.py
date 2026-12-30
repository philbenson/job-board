"""``/stars/{posting_id}``: star one of the signed-in person's leads, or take the star away.

Invariant: a person stars only what was rated for them, as with a mark, and
changes only their own stars. A posting that is not there, one never rated for
them and another person's lead all answer the same 404.

A star covers its posting's job on every board (``job_board.postings.duplicates``), so
taking it away removes every star they have on that job, whichever board's
posting is named. Where the starred leads stand is said by ``order`` in
``job_board.lead_search``.

Invariant: two requests at once end as one after the other would. Each change
is one statement, and changes nothing when there is nothing left to change, so
neither takes the person's turn first, as a mark does.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import LeadStar, Person, Posting
from job_board.postings.duplicates import rating_read, stars_of_job
from job_board.web.posting_id import PostingId
from job_board.web.recognized_refusals import NO_SUCH_LEAD, LeadNotThere
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

router = APIRouter()


@router.put(
    "/stars/{posting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**SIGN_IN_REQUIRED, 404: {"model": LeadNotThere, "description": "No such lead"}},
)
async def star(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Star one of the person's leads, open or closed, which then stands above their others."""
    rated = await session.scalar(
        select(rating_read(Posting, person.id)).where(Posting.id == posting_id)
    )
    if rated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    await session.execute(
        insert(LeadStar)
        .values(person_id=person.id, posting_id=posting_id)
        .on_conflict_do_nothing(index_elements=[LeadStar.person_id, LeadStar.posting_id])
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/stars/{posting_id}", status_code=status.HTTP_204_NO_CONTENT, responses=SIGN_IN_REQUIRED
)
async def unstar(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Take the person's star off a posting's job, on every board; the same answer with none."""
    job_key = select(Posting.job_key).where(Posting.id == posting_id).scalar_subquery()
    await session.execute(
        delete(LeadStar).where(
            LeadStar.person_id == person.id,
            LeadStar.posting_id.in_(stars_of_job(person.id, job_key).correlate(None)),
        )
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
