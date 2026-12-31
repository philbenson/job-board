"""The jobs that a person added, as they are listed to them.

Invariant: a person sees only the jobs that they added, and only their own ratings and marks of
them. What a board or the person has on another posting of the job is found by the rules of
``job_board.postings.duplicates``.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from job_board.models import Posting, Score
from job_board.postings.duplicates import gives_way, kind_of_mark, rating_read
from job_board.table_codes import MarkKind

OwnScoring = Literal["no_text", "not_yet", "scored", "unreadable"]


class ListedOwnJob(BaseModel):
    """One of the person's own jobs, without its text."""

    posting_id: int
    title: str
    company: str
    location: str | None
    url: str | None = Field(description="The address that they gave, which nothing opened.")
    found_at: datetime
    closed_at: datetime | None
    scoring: OwnScoring = Field(
        description="A job without a text is never rated. One whose answer could not be read is "
        "not asked about again, and neither is one that they marked or that has closed."
    )
    score: int | None = Field(ge=1, le=5)
    fit: int | None = Field(ge=0, le=100)
    marked: MarkKind | None = Field(
        description="What they did about this job, on this posting or a board's."
    )
    on_a_board: bool = Field(
        description="Whether a job board has listed the job since they found it, and one of its "
        "postings is then the one that the leads or the closed jobs show."
    )


class OwnJobs(BaseModel):
    """A page of the jobs the person added, the newest found first, and how many there are."""

    jobs: list[ListedOwnJob]
    total: int


def _page_of(person_id: int, *, offset: int, limit: int) -> Select[*tuple[Any, ...]]:
    newest_found_first = (Posting.first_seen_at.desc(), Posting.id.desc())
    # Chosen first, so that a rating and a mark are looked up for these alone.
    on_the_page = (
        select(Posting.id)
        .where(Posting.person_id == person_id)
        .order_by(*newest_found_first)
        .offset(offset)
        .limit(limit)
        .subquery()
    )
    # The answer about the posting itself, and the rating to show, which may be of its copy.
    answer, rating = aliased(Score), aliased(Score)
    scoring = case(
        (rating.id.is_not(None), "scored"),
        (answer.id.is_not(None), "unreadable"),
        (Posting.content_html.is_(None), "no_text"),
        else_="not_yet",
    )
    return (
        select(
            Posting.id.label("posting_id"),
            Posting.title,
            Posting.company,
            Posting.location,
            func.nullif(Posting.url, "").label("url"),
            Posting.first_seen_at.label("found_at"),
            Posting.closed_at,
            scoring.label("scoring"),
            rating.score,
            rating.fit,
            kind_of_mark(person_id).label("marked"),
            gives_way(person_id).label("on_a_board"),
        )
        .join(on_the_page, on_the_page.c.id == Posting.id)
        .outerjoin(answer, and_(answer.posting_id == Posting.id, answer.person_id == person_id))
        .outerjoin(rating, rating.id == rating_read(Posting, person_id))
        .order_by(*newest_found_first)
    )


async def own_jobs_of(session: AsyncSession, person_id: int, *, offset: int, limit: int) -> OwnJobs:
    theirs = select(func.count()).select_from(Posting).where(Posting.person_id == person_id)
    total = (await session.execute(theirs)).scalar_one()
    found = await session.execute(_page_of(person_id, offset=offset, limit=limit))
    jobs = [ListedOwnJob.model_validate(row, from_attributes=True) for row in found]
    # Two statements, so a job added between them could leave the count behind.
    return OwnJobs(jobs=jobs, total=max(total, offset + len(jobs) if jobs else 0))
