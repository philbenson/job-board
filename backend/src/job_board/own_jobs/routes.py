"""``/own-jobs``: a person adds a job themselves, lists the ones they added, and corrects, closes
and removes one.

Invariant: a person reads, changes and removes here only the jobs that they added. A posting of a
board, a job that another person added and one that is not there all answer the same 404.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks.saving import WouldLoseUpdates
from job_board.models import LARGEST_BIGINT, Person
from job_board.own_jobs.saving import add_job, correct_job, remove_job
from job_board.postings.own import (
    MOST_JOBS,
    Correction,
    JobToAdd,
    OwnJob,
    OwnJobAsSaid,
    SameWords,
    TooManyJobs,
    as_said,
)
from job_board.postings.own_list import OwnJobs, own_jobs_of
from job_board.text.number_with_noun import with_noun
from job_board.web.posting_id import PostingId
from job_board.web.recognized_refusals import NO_SUCH_LEAD, LeadNotThere
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person
from job_board.web.writes_after_deletion import DATA_DELETED

MAX_OWN_JOBS = 100  # a page
TOO_MANY = f"You have added {MOST_JOBS:,} jobs, the most you can have. Remove one to add another."

router = APIRouter()


class AlreadyAdded(BaseModel):
    detail: str
    first: OwnJob  # the one they have


class RemovalRefused(BaseModel):
    detail: str
    updates: int  # how many would go


def _already_added(first: OwnJob) -> JSONResponse:
    body = AlreadyAdded(
        detail=f"You already added this job: {first.title} at {first.company}.", first=first
    )
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump())


NOT_THERE: dict[int | str, dict[str, Any]] = {
    404: {"model": LeadNotThere, "description": "No such job of theirs"}
}


@router.get("/own-jobs", responses=SIGN_IN_REQUIRED)
async def read_own_jobs(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    offset: Annotated[int, Query(ge=0, le=LARGEST_BIGINT)] = 0,
) -> OwnJobs:
    """The jobs that the person added, the newest found first, from the ``offset``-th on."""
    return await own_jobs_of(session, person.id, offset=offset, limit=MAX_OWN_JOBS)


@router.post(
    "/own-jobs",
    response_model=OwnJob,  # a refusal is returned as its own response
    status_code=status.HTTP_201_CREATED,
    responses={
        **SIGN_IN_REQUIRED,
        409: {
            "model": AlreadyAdded | Refused,
            "description": f"{DATA_DELETED}, they have a job with the same company, title and "
            "place, or they have as many as one person can",
        },
    },
)
async def add_own_job(
    job: JobToAdd,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OwnJob | JSONResponse:
    """Add a job, which no other person who uses the service sees. Once it has a text, it is
    rated as the others are.
    """
    try:
        return await add_job(session, person.id, job)
    except SameWords as same:
        return _already_added(same.first)
    except TooManyJobs:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=TOO_MANY) from None


@router.get("/own-jobs/{posting_id}", responses={**SIGN_IN_REQUIRED, **NOT_THERE})
async def read_own_job(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OwnJobAsSaid:
    """Read a job that the person added as they gave it, to correct it."""
    job = await as_said(session, person.id, posting_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    return job


@router.patch(
    "/own-jobs/{posting_id}",
    response_model=OwnJob,  # a refusal is returned as its own response
    responses={
        **SIGN_IN_REQUIRED,
        **NOT_THERE,
        409: {
            "model": AlreadyAdded,
            "description": "They have another job with the company, title and place it would get",
        },
    },
)
async def correct_own_job(
    posting_id: PostingId,
    correction: Correction,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OwnJob | JSONResponse:
    """Correct a job that the person added, or close it with its day, or open it again with null.

    A job that was rated is not rated again, whatever is corrected.
    """
    try:
        corrected = await correct_job(session, person.id, posting_id, correction)
    except SameWords as same:
        return _already_added(same.first)
    if corrected is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    return corrected


@router.delete(
    "/own-jobs/{posting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        **NOT_THERE,
        409: {
            "model": RemovalRefused,
            "description": "More updates would go with the job than the person was told of",
        },
    },
)
async def remove_own_job(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    losing: Annotated[
        int,
        Query(
            ge=0,
            description="How many updates of their application the person was told would go with "
            "it. Only the number is compared.",
        ),
    ] = 0,
) -> Response:
    """Remove a job that the person added, with its rating, their mark, star, note and documents
    on it, and what was written about it. What they have on a board's posting of the job stays.
    """
    try:
        removed = await remove_job(session, person.id, posting_id, losing)
    except WouldLoseUpdates as refusal:
        body = RemovalRefused(
            detail=f"Your application to this job has {with_noun(refusal.updates, 'update')}, "
            "which would go with it. Nothing was removed.",
            updates=refusal.updates,
        )
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump())
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
