"""How what a person asked to have written about a job stands, as they are told it."""

from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.duplicates import rating_read
from job_board.model_runs.asking import left_today
from job_board.model_runs.run_errors import InterviewFailure
from job_board.models import Posting
from job_board.writings.store import Document, Writing, progress_of


class WritingOfJob(BaseModel):
    """What there is of one kind about one job but the document, and how many more to ask for."""

    running: bool = Field(description="Whether another is being written.")
    last_asked: int | None = Field(
        description="The number of the last one asked for, whatever became of it. A higher one "
        "than before says that another was asked for since."
    )
    failure: InterviewFailure | None = Field(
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
    """The person's document about the posting's job and the rest, or None if it is no lead."""
    found = await progress_of(session, kind, person_id, posting_id)
    if found.last_asked is None:
        rated = select(rating_read(Posting, person_id)).where(Posting.id == posting_id)
        if await session.scalar(rated) is None:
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
