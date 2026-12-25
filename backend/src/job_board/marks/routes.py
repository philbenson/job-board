"""``/marks``: the jobs the signed-in person applied for, and the ones they passed on.

Invariant: a person reads, makes and takes back only their own marks, and marks
only what was rated for them. A posting that is not there, one never rated for
them and another person's lead all answer the same 404.

A marked job leaves the person's leads at once and is not rated for them again
(``job_board.duplicates`` says which postings that covers). Its lead is kept as
they saw it, so the list reads the same after the posting closes, changes or is
rated anew. A job they applied for comes with what has happened since, which
``job_board.marks.update_routes`` writes.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.marks.reading import Mark, Marks, as_marks_has_it, marks_of
from job_board.marks.saving import (
    MarkedOtherwise,
    MarkedSince,
    MarkKind,
    WouldLoseUpdates,
    mark_lead,
    take_back,
)
from job_board.models import Person
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person
from job_board.profile_rules import checked_text

MAX_MARKS = 100  # a page, as of the leads
LARGEST_ID = 2**63 - 1
MAX_REASON_LENGTH = 200  # a sentence, which is what the interviewer reads

NO_SUCH_LEAD = "no such lead"
NO_SUCH_MARK = "no such mark"

OTHER_MARK: dict[MarkKind, str] = {
    "applied": "You already marked this job as applied. Undo that first to pass on it.",
    "passed": "You already passed on this job. Undo that first to mark it as applied.",
}

NEWER_MARK: dict[MarkKind, str] = {
    "applied": "This job has a newer mark than the one shown: you applied to it. Nothing was "
    "undone. Reload the page to see it.",
    "passed": "This job has a newer mark than the one shown: you passed on it. Nothing was "
    "undone. Reload the page to see it.",
}

PostingId = Annotated[int, Path(ge=1, le=LARGEST_ID)]
Reason = Annotated[str, AfterValidator(checked_text("a reason", MAX_REASON_LENGTH))]

router = APIRouter()


class Applied(BaseModel):
    """The body that marks a lead as applied for."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["applied"]


class Passed(BaseModel):
    """The body that passes on a lead, with why if they care to say."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["passed"]
    reason: Reason | None = None


class MarkRefused(BaseModel):
    detail: str
    marked: MarkKind  # what the job is marked as


class UndoRefused(BaseModel):
    detail: str
    updates: int  # how many would go


def _would_lose(updates: int) -> str:
    """Said beside a lead just marked too, where its updates are not shown, so it says where.

    The page says the same when this answer is lost: ``wouldLose`` in
    ``frontend/src/components/useLeadChanges.ts``, to be reworded with this.
    """
    return (
        f"This application has {updates} update{'' if updates == 1 else 's'}, which would go "
        "with it. To undo it all the same, use its Undo among the jobs you applied to."
    )


@router.get("/marks", responses=SIGN_IN_REQUIRED)
async def read_marks(
    kind: MarkKind,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    offset: Annotated[int, Query(ge=0, le=LARGEST_ID)] = 0,
) -> Marks:
    """The signed-in person's marks of one kind, newest first, from the ``offset``-th on."""
    return await marks_of(session, person.id, kind, offset=offset, limit=MAX_MARKS)


@router.put(
    "/marks/{posting_id}",
    response_model=Mark,  # a refusal is returned as its own response
    responses={
        **SIGN_IN_REQUIRED,
        404: {"model": Refused, "description": "No such lead"},
        409: {"model": MarkRefused, "description": "The job is marked as the other kind"},
    },
)
async def mark(
    posting_id: PostingId,
    to_mark: Annotated[Applied | Passed, Field(discriminator="kind")],
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Mark | JSONResponse:
    """Mark one of the person's leads, or answer the mark its job already has."""
    reason = to_mark.reason if isinstance(to_mark, Passed) else None
    try:
        made = await mark_lead(session, person.id, posting_id, to_mark.kind, reason)
    except MarkedOtherwise as other:
        body = MarkRefused(detail=OTHER_MARK[other.kind], marked=other.kind)
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump())
    if made is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_LEAD)
    return await as_marks_has_it(session, made)


@router.delete(
    "/marks/{posting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        404: {"model": Refused, "description": "No such mark"},
        409: {
            "model": UndoRefused | MarkRefused,
            "description": "More updates would go with the mark than the person was told of, or "
            "it is not the mark named",
        },
    },
)
async def take_mark_back(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    losing: Annotated[
        int,
        Query(
            ge=0,
            description="How many updates the person was told would go with it. Only the number "
            "is compared: one update swapped for another since is not noticed.",
        ),
    ] = 0,
    marked_at: Annotated[
        AwareDatetime | None,
        Query(
            description="When the mark the person was shown was made, as the mark says it. One "
            "made since is then left as it is. Without it, whichever mark is there is taken back."
        ),
    ] = None,
) -> Response:
    """Take back the person's mark on a posting, which is a lead again if it is still open."""
    try:
        taken = await take_back(session, person.id, posting_id, losing, marked_at)
    except MarkedSince as since:
        newer = MarkRefused(detail=NEWER_MARK[since.kind], marked=since.kind)
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=newer.model_dump())
    except WouldLoseUpdates as refusal:
        body = UndoRefused(detail=_would_lose(refusal.updates), updates=refusal.updates)
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump())
    if not taken:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_MARK)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
