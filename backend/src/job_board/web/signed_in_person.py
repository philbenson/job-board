"""The signed-in person, for any route that needs one.

Invariant: every route that depends on ``current_person`` gets exactly the
person whose valid session token came with the request, or answers 401. Every
refusal answers alike, so a caller learns nothing about why; the reason goes
to the log as a short code and never with the token or its claims.

Invariant: one row per person, even when their first two requests arrive at once.
"""

import logging
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Person
from job_board.settings import Settings
from job_board.web.request_state import get_session, get_settings
from job_board.web.session_tokens import TokenRefused, verify_session_token

logger = logging.getLogger(__name__)


class Refused(BaseModel):
    detail: str


SIGN_IN_REQUIRED: dict[int | str, dict[str, Any]] = {
    401: {"model": Refused, "description": "No valid session token"}
}

# Never refuses by itself, so that every refusal goes through ``signed_in_user_id``.
BEARER = HTTPBearer(auto_error=False, description="A Clerk session token.")


# Twice, since a deletion asked for from another tab can take the row before it is read back.
ADDED_AT_MOST = 2


def signed_in_user_id(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(BEARER)],
) -> str:
    """The Clerk user id of a valid ``Authorization: Bearer`` token, or 401."""
    try:
        if credentials is None:
            # No header, or one that is not "Bearer" followed by a token.
            present = bool(request.headers.get("Authorization"))
            raise TokenRefused("malformed" if present else "missing")
        return verify_session_token(credentials.credentials, settings)
    except TokenRefused as refusal:
        logger.info("sign-in refused: %s", refusal.reason)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="sign-in required",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


async def current_person(
    clerk_user_id: Annotated[str, Depends(signed_in_user_id)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Person:
    """The person the token names, added on their first request.

    The insert runs only when the read finds nobody, or the id sequence would advance on
    every request.
    """
    by_user_id = select(Person).where(Person.clerk_user_id == clerk_user_id)
    for _ in range(ADDED_AT_MOST):
        person = await session.scalar(by_user_id)
        if person is not None:
            return person
        await session.execute(
            insert(Person)
            .values(clerk_user_id=clerk_user_id)
            .on_conflict_do_nothing(index_elements=[Person.clerk_user_id])
        )
        await session.commit()
    return (await session.scalars(by_user_id)).one()
