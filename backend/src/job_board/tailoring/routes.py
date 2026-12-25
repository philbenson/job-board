"""``/leads/{posting_id}/resume``: ask for a resume tailored for a job, read it, change it, or
throw it away.

Invariant: one is written down only once it may be asked for: with a working key, for a
job rated for the person, from a resume whose text they checked, with no other of theirs
still being written, and with one left of the day's. Its run starts once it is committed.

Invariant: nothing is changed or thrown away, and no change of the person's is replaced,
on the word of a page that does not show it as it stands. So each request that would names
the one it shows, and how often that one had been changed.

One is of its job on every board, so whichever posting of it the path names, the answer is
the same. Nothing here logs a resume, and a refusal quotes nothing of it.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import AfterValidator, Field
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.late_writes import DATA_DELETED
from job_board.marks.routes import NO_SUCH_LEAD, PostingId
from job_board.model_runs import ModelRuns, model_runs
from job_board.models import Person
from job_board.on_request.checked_resume import NoCheckedResume
from job_board.on_request.refusals import NOT_A_LEAD, Refusals, refused_as
from job_board.on_request.runs import ChatModelFactory, RunServices
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person, get_settings
from job_board.providers.named import ANY_NAME
from job_board.resumes.text_routes import TextRefused
from job_board.resumes.text_rules import checked_resume_text
from job_board.settings import Settings
from job_board.tailoring.asking import (
    AsShown,
    ChangedSince,
    ResumeOfJob,
    resume_of,
    take_resume,
)
from job_board.tailoring.editing import NextUnderWay, NotAsShown, save_edit, throw_resume_away
from job_board.tailoring.limits import RESUMES_A_DAY
from job_board.tailoring.runs import write_resume

NO_CHECKED_RESUME = (
    "A tailored resume is written from your own: save one and check the text read from it first"
)
REFUSALS = Refusals(
    no_working_key=f"Tailoring your resume needs a working {ANY_NAME} key saved first",
    still_running="Your last tailored resume is still being written; wait for it to finish",
    none_left=f"You have asked for {RESUMES_A_DAY} tailored resumes in the last 24 hours, the "
    "most you can. You can ask for the next in",
)
# Each says what was done, and is true of every way to come to it: a change in another
# tab, another one written since, and one that is gone, with the rest of their data or not.
CHANGES_NOT_SHOWN = (
    "You changed this resume since this page read it, and another would take its place, so no "
    "other was asked for"
)
NOT_SAVED = (
    "This resume was changed, written again or thrown away since this page read it, so nothing "
    "was saved"
)
NEXT_UNDER_WAY = (
    "Another resume for this job is being written and would take the place of this one, so "
    "nothing was saved"
)
NOT_THROWN_AWAY = (
    "This resume was changed or written again since this page read it, so nothing was thrown away"
)

router = APIRouter()


class TheirText(AsShown):
    """What a person makes of the resume named, or null to go back to what was written."""

    text: Annotated[str, AfterValidator(checked_resume_text)] | None = Field(
        description="The whole of it, under the rules that a resume's text keeps."
    )


def tailoring_model_factory() -> ChatModelFactory | None:
    """None, for the real model of the provider the key is of; the tests put a scripted one here."""
    return None


def resume_services(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    model_factory: Annotated[ChatModelFactory | None, Depends(tailoring_model_factory)],
) -> RunServices:
    return RunServices(
        sessionmaker=request.app.state.sessionmaker,
        service_key=settings.model_key_encryption_key.get_secret_value(),
        model_factory=model_factory,
    )


async def _resume_of(session: AsyncSession, person_id: int, posting_id: int) -> ResumeOfJob:
    found = await resume_of(session, person_id, posting_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_LEAD)
    return found


@router.post(
    "/leads/{posting_id}/resume",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **SIGN_IN_REQUIRED,
        **NOT_A_LEAD,
        409: {
            "model": Refused,
            "description": f"{DATA_DELETED}, or a tailored resume needs a working key and a "
            "resume whose text the person checked, or their last one is still being written, or "
            "the one that stands holds changes of theirs that the page did not name",
        },
        429: {"model": Refused, "description": "As many as one person can have in a day"},
    },
)
async def ask_for_resume(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    services: Annotated[RunServices, Depends(resume_services)],
    runs: Annotated[ModelRuns, Depends(model_runs)],
    shown: AsShown | None = None,
) -> ResumeOfJob:
    """Has the person's resume tailored for the job, in place of the last one once it is.

    The body names the one the page shows, which matters only when the person changed it.
    """
    person_id = person.id
    try:
        with refused_as(REFUSALS):
            asked = await take_resume(session, person_id, posting_id, shown)
    except NoCheckedResume:
        raise HTTPException(status.HTTP_409_CONFLICT, NO_CHECKED_RESUME) from None
    except ChangedSince:
        raise HTTPException(status.HTTP_409_CONFLICT, CHANGES_NOT_SHOWN) from None
    runs.start(write_resume(services, asked))
    return await _resume_of(session, person_id, posting_id)


@router.get("/leads/{posting_id}/resume", responses={**SIGN_IN_REQUIRED, **NOT_A_LEAD})
async def read_tailored_resume(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ResumeOfJob:
    """The resume tailored for the job as it stands, and how many more they may ask for."""
    return await _resume_of(session, person.id, posting_id)


# The declared 422 is the app's validation answer, which quotes nothing of the text.
@router.put(
    "/leads/{posting_id}/resume/text",
    responses={
        **SIGN_IN_REQUIRED,
        409: {
            "model": Refused,
            "description": f"{DATA_DELETED}, or the one named does not stand as it was named, or "
            "another is being written",
        },
        422: {
            "model": TextRefused,
            "description": "The text breaks one of its rules, or the body is of another shape",
        },
    },
)
async def save_their_text(
    posting_id: PostingId,
    body: TheirText,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ResumeOfJob:
    """Keep the person's own text of the resume named, or go back to what was written.

    Nothing checks that text against their resume.
    """
    person_id = person.id
    shown = AsShown(resume=body.resume, edits=body.edits)
    try:
        await save_edit(session, person_id, posting_id, shown, body.text)
    except NotAsShown:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_SAVED) from None
    except NextUnderWay:
        raise HTTPException(status.HTTP_409_CONFLICT, NEXT_UNDER_WAY) from None
    await session.commit()
    return await _resume_of(session, person_id, posting_id)


@router.delete(
    "/leads/{posting_id}/resume",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        409: {"model": Refused, "description": "The one that stands is not as it was named"},
    },
)
async def throw_tailored_resume_away(
    posting_id: PostingId,
    shown: Annotated[AsShown, Query()],
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Throw away the resume named, for good; the same answer when it is gone already."""
    try:
        await throw_resume_away(session, person.id, posting_id, shown)
    except NotAsShown:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_THROWN_AWAY) from None
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
