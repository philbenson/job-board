"""``DELETE /me``: a signed-in person has everything the service keeps of them removed."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.deletion.removal import StillBeingSaved, delete_everything_of
from job_board.models import Person
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person

STILL_BEING_SAVED = (
    "Your data is not deleted yet: something of yours was still being saved. "
    "Try again, and that finishes it."
)

router = APIRouter()


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        503: {
            "model": Refused,
            "description": "Not deleted yet: something of the person's was still being saved",
        },
    },
)
async def delete_my_data(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Deletes everything kept of the signed-in person.

    A person with nothing kept is answered alike, so asking twice is safe. Their
    sign-in is not touched, and their next request starts again from nothing.
    """
    try:
        await delete_everything_of(session, person.id)
    except StillBeingSaved:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=STILL_BEING_SAVED
        ) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
