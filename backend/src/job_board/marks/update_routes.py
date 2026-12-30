"""``/marks/{posting_id}/updates``: what happened after the signed-in person applied for a job.

Invariant: a person writes only on their own applications. A posting they never
marked, one they passed on and another person's application all answer the same
404, and so do an update that is not there and one that is on another
application.

The updates are read with the marks they are on, in ``GET /marks``.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks import updates
from job_board.marks.updates import (
    MAX_UPDATES,
    NoSuchMark,
    NoSuchUpdate,
    TooManyUpdates,
    Update,
    UpdateToWrite,
)
from job_board.models import LARGEST_BIGINT, Person
from job_board.web.posting_id import PostingId
from job_board.web.recognized_refusals import (
    NO_SUCH_MARK,
    NO_SUCH_UPDATE,
    MarkNotThere,
    MarkOrUpdateNotThere,
)
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person

TOO_MANY = (
    f"This application has {MAX_UPDATES} updates, the most it can hold. Remove one to add another."
)

UpdateId = Annotated[int, Path(ge=1, le=LARGEST_BIGINT)]

NOT_THERE: dict[int | str, dict[str, Any]] = {
    404: {"model": MarkOrUpdateNotThere, "description": "No such mark, or no such update on it"}
}

router = APIRouter(prefix="/marks/{posting_id}/updates")


@contextmanager
def _answering_not_found() -> Iterator[None]:
    try:
        yield
    except NoSuchMark:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_MARK) from None
    except NoSuchUpdate:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_UPDATE) from None


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        **SIGN_IN_REQUIRED,
        404: {"model": MarkNotThere, "description": "No such mark"},
        409: {"model": Refused, "description": "The application holds all the updates it can"},
    },
)
async def add_update(
    posting_id: PostingId,
    to_write: UpdateToWrite,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Update:
    """Add an update to the person's application for this posting."""
    with _answering_not_found():
        try:
            return await updates.add_update(session, person.id, posting_id, to_write)
        except TooManyUpdates:
            raise HTTPException(status.HTTP_409_CONFLICT, TOO_MANY) from None


@router.put("/{update_id}", responses={**SIGN_IN_REQUIRED, **NOT_THERE})
async def correct_update(
    posting_id: PostingId,
    update_id: UpdateId,
    to_write: UpdateToWrite,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Update:
    """Replace what one update says: its day, its stage and its note."""
    with _answering_not_found():
        return await updates.correct_update(session, person.id, posting_id, update_id, to_write)


@router.delete(
    "/{update_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**SIGN_IN_REQUIRED, **NOT_THERE},
)
async def remove_update(
    posting_id: PostingId,
    update_id: UpdateId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Remove one update from the person's application for this posting."""
    with _answering_not_found():
        await updates.remove_update(session, person.id, posting_id, update_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
