"""How what a person asked to have written about a job stands, as they are told it."""

from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.model_runs.asking import left_today
from job_board.postings.duplicates import is_theirs_to_act_on
from job_board.table_codes import RunFailure
from job_board.writings.store import Document, Writing, progress_of


class WritingOfJob(BaseModel):
    """What there is of one kind about one job but the document, and how many more to ask for."""

    running: bool = Field(description="Whether another is being written.")
    last_asked: int | None = Field(
        description="The number of the last one asked for, whatever became of it. A higher one "
        "than before says that another was asked for since."
    )
    failure: RunFailure | None = Field(
        description="Why the last one asked for was not written; the one before it stays."
    )
    left: int = Field(description="How many may still be asked for, of those in any 24 hours.")
    a_day: int
    next_at: datetime | None = Field(
        description="When the next may be asked for, while none is left."
    )


async def state_of_job(
    session: AsyncSession, kind: Writing, person_id: int, posting_id: int
) -> tuple[Document | None, WritingOfJob] | None:
    """None if the posting is no lead of the person's and no row of the kind is about its job."""
    found = await progress_of(session, kind, person_id, posting_id)
    if found.last_asked is None and not await is_theirs_to_act_on(session, person_id, posting_id):
        return None
    left = await left_today(session, kind, person_id)
    return found.document, WritingOfJob(
        running=found.running,
        last_asked=found.last_asked,
        failure=found.failure,
        left=left.count,
        a_day=kind.a_day,
        next_at=left.next_at,
    )
