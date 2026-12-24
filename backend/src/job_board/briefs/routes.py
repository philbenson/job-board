"""``/leads/{posting_id}/brief``: ask for a brief about a job, read it, or throw it away.

Invariant: a brief is written down only once it may be asked for: with a working key,
about a job rated for the person, from a resume whose text they checked, with no other
of theirs still being written, and with one left of the day's. Its run starts once it
is committed.

A brief is of its job on every board, so whichever posting of it the path names, the
answer is the same. It is thrown away by its own number as well, since a page left open
may show one that was written again since. Nothing here logs a brief, and a refusal
quotes nothing of it.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.briefs.asking import (
    BRIEFS,
    BriefOfJob,
    NoCheckedResume,
    brief_of,
    take_brief,
)
from job_board.briefs.limits import BRIEFS_A_DAY
from job_board.briefs.runs import write_brief
from job_board.database import get_session
from job_board.late_writes import DATA_DELETED
from job_board.marks.routes import LARGEST_ID, NO_SUCH_LEAD, PostingId
from job_board.model_runs import ModelRuns, model_runs
from job_board.models import Person
from job_board.on_request.refusals import Refusals, refused_as
from job_board.on_request.runs import ChatModelFactory, RunServices
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person, get_settings
from job_board.providers.named import ANY_NAME
from job_board.settings import Settings
from job_board.writings import throw_away

NO_CHECKED_RESUME = (
    "A brief is written from your resume: save one and check the text read from it first"
)
REFUSALS = Refusals(
    no_working_key=f"A brief needs a working {ANY_NAME} key saved first",
    still_running="Your last brief is still being written; wait for it to finish",
    none_left=f"You have asked for {BRIEFS_A_DAY} briefs in the last 24 hours, the most you "
    "can. You can ask for the next in",
)
LATER_STANDS = "A newer brief about this job was written since, so nothing was thrown away"
NOT_A_LEAD: dict[int | str, dict[str, Any]] = {
    404: {"model": Refused, "description": "No such lead"}
}

router = APIRouter()


def brief_model_factory() -> ChatModelFactory | None:
    """None, for the real model of the provider the key is of; the tests put a scripted one here."""
    return None


def brief_services(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    model_factory: Annotated[ChatModelFactory | None, Depends(brief_model_factory)],
) -> RunServices:
    return RunServices(
        sessionmaker=request.app.state.sessionmaker,
        service_key=settings.model_key_encryption_key.get_secret_value(),
        model_factory=model_factory,
    )


async def _brief_of(session: AsyncSession, person_id: int, posting_id: int) -> BriefOfJob:
    found = await brief_of(session, person_id, posting_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_LEAD)
    return found


@router.post(
    "/leads/{posting_id}/brief",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **SIGN_IN_REQUIRED,
        **NOT_A_LEAD,
        409: {
            "model": Refused,
            "description": f"{DATA_DELETED}, or a brief needs a working key and a resume whose "
            "text the person checked, or their last brief is still being written",
        },
        429: {"model": Refused, "description": "As many briefs as one person can have in a day"},
    },
)
async def ask_for_brief(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    services: Annotated[RunServices, Depends(brief_services)],
    runs: Annotated[ModelRuns, Depends(model_runs)],
) -> BriefOfJob:
    """Has a brief about the job written, in place of the last one once it is; read it to see."""
    person_id = person.id
    try:
        with refused_as(REFUSALS):
            asked = await take_brief(session, person_id, posting_id)
    except NoCheckedResume:
        raise HTTPException(status.HTTP_409_CONFLICT, NO_CHECKED_RESUME) from None
    runs.start(write_brief(services, asked))
    return await _brief_of(session, person_id, posting_id)


@router.get("/leads/{posting_id}/brief", responses={**SIGN_IN_REQUIRED, **NOT_A_LEAD})
async def read_brief(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> BriefOfJob:
    """The person's brief about the job as it stands, and how many more they may ask for."""
    return await _brief_of(session, person.id, posting_id)


@router.delete(
    "/leads/{posting_id}/brief",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        409: {"model": Refused, "description": "A newer brief about the job stands"},
    },
)
async def throw_brief_away(
    posting_id: PostingId,
    brief: Annotated[int, Query(ge=1, le=LARGEST_ID, description="Which one, by its id.")],
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Throw away the brief named, for good; the same answer when it is gone already."""
    if not await throw_away(session, BRIEFS, person.id, posting_id, brief):
        raise HTTPException(status.HTTP_409_CONFLICT, LATER_STANDS)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
