"""``/links``: the jobs the signed-in person added by pasting their addresses.

Invariant: a pasted address is never asked for, stored, logged or answered
back. It is read for the posting it names (see ``addresses``) and dropped; the
fetcher reads that posting's board on its next daily run.

Invariant: a person reads, adds and removes only their own links. Another
person's link, one already removed and one that never was all answer the same
404, and adding a posting someone else has pasted answers as any new one does.
The answer does tell one thing: a new link to a board outside the fetcher's
settings that is "open" at once shows someone has pasted a link to that board
before, though not who, nor which job.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.links.addresses import LONGEST_ADDRESS, AddressRefused, read_address
from job_board.links.saving import (
    MOST_IN_A_DAY,
    MOST_LIVE_LINKS,
    CapReached,
    add_link,
    remove_link,
)
from job_board.links.standing import Link, link_from, links_statement
from job_board.models import LARGEST_BIGINT, PastedLink, Person
from job_board.web.recognized_refusals import NO_SUCH_LINK, LinkNotThere
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person
from job_board.web.wait_in_words import in_words
from job_board.web.writes_after_deletion import DATA_DELETED

RefusalReason = Literal[
    "too-long",
    "employer-page",
    "european-lever",
    "not-a-job-address",
    "too-many-links",
    "too-many-today",
]

REFUSALS: dict[RefusalReason, tuple[int, str]] = {
    "too-long": (
        422,
        f"That address is too long. Paste only the job's own address, up to {LONGEST_ADDRESS} "
        "characters.",
    ),
    "employer-page": (
        422,
        "That is the employer's own page, which does not say which Greenhouse board the job is "
        "on. If it links to the job on Greenhouse, paste that address instead; it starts with "
        "https://job-boards.greenhouse.io/ or https://boards.greenhouse.io/.",
    ),
    "european-lever": (
        422,
        "That job is on Lever's European site, whose boards are not read yet. Jobs on "
        "https://jobs.lever.co/ are.",
    ),
    "not-a-job-address": (
        422,
        "That is not the address of one job on Greenhouse, Lever or Ashby. Open the job there "
        "and paste its whole address, which starts with https://, such as "
        "https://job-boards.greenhouse.io/company/jobs/1234567. If you did, its board's name may "
        "be one this app cannot read yet.",
    ),
    "too-many-links": (
        409,
        f"You have {MOST_LIVE_LINKS} links, the most you can have at once. Remove one to add "
        "another. The job you remove keeps its score, but leaves your leads if nothing else "
        "reads its board.",
    ),
    "too-many-today": (
        429,
        f"You have added {MOST_IN_A_DAY} links in the last 24 hours, the most you can, counting "
        "the ones you removed. You can add the next in",  # the wait is named after it
    ),
}

router = APIRouter()


class LinkToAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(json_schema_extra={"maxLength": LONGEST_ADDRESS})  # as it is sent


class Links(BaseModel):
    links: list[Link]  # newest first


class LinkRefused(BaseModel):
    detail: str
    reason: RefusalReason


def refused(refusal: AddressRefused | CapReached) -> JSONResponse:
    status_code, detail = REFUSALS[refusal.reason]
    if isinstance(refusal, CapReached) and refusal.wait is not None:
        detail = f"{detail} {in_words(refusal.wait)}."
    body = LinkRefused(detail=detail, reason=refusal.reason)
    return JSONResponse(status_code=status_code, content=body.model_dump())


@router.get("/links", responses=SIGN_IN_REQUIRED)
async def read_links(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Links:
    """The signed-in person's links, newest first, each with how it stands now."""
    rows = await session.execute(links_statement(person.id))
    return Links(links=[link_from(row) for row in rows])


# The declared 422 replaces FastAPI's validation 422 in the API description. A
# body FastAPI cannot read at all still gets its list-shaped 422, from the
# app's one validation answer, which never quotes it.
@router.post(
    "/links",
    response_model=Link,  # a refusal is returned as its own response
    status_code=status.HTTP_201_CREATED,
    responses={
        **SIGN_IN_REQUIRED,
        200: {"model": Link, "description": "The link there already is to that posting"},
        404: {"model": LinkNotThere, "description": "That link was removed as it was found"},
        409: {
            "model": LinkRefused | Refused,
            "description": f"{DATA_DELETED}, or they have as many links as one person can have",
        },
        422: {"model": LinkRefused, "description": "Not the address of one job on a known source"},
        429: {"model": LinkRefused, "description": "As many links as one person can add in a day"},
    },
)
async def add_pasted_link(
    to_add: LinkToAdd,
    response: Response,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Link | JSONResponse:
    """Add the posting an address names to the person's links, or answer the one there is."""
    person_id = person.id
    try:
        address = read_address(to_add.address)
        link_id, added = await add_link(session, person_id, address)
    except (AddressRefused, CapReached) as refusal:
        return refused(refusal)
    if not added:
        response.status_code = status.HTTP_200_OK
    row = (
        await session.execute(links_statement(person_id).where(PastedLink.id == link_id))
    ).one_or_none()
    if row is None:  # removed, from another tab, since it was found
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LINK)
    return link_from(row)


@router.delete(
    "/links/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**SIGN_IN_REQUIRED, 404: {"model": LinkNotThere, "description": "No such link"}},
)
async def remove_pasted_link(
    link_id: Annotated[int, Path(ge=1, le=LARGEST_BIGINT)],
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Take one of the person's links off their list; its row stays, marked removed."""
    if not await remove_link(session, person.id, link_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LINK)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
