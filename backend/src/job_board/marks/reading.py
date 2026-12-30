"""A person's marks as they are read back: one, or a page of one kind.

Each has its lead as it stood when they made the mark, what has happened since
they applied, whether the posting is still open, and what they have had written about it.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import RowMapping, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.leads.listed_writings import has_each_writing
from job_board.leads.listing import Lead
from job_board.marks.updates import Update, updates_on
from job_board.models import LeadMark, Posting
from job_board.table_codes import MarkKind


class Mark(BaseModel):
    """One job the person marked, with its lead as it stood then."""

    posting_id: int
    kind: MarkKind
    reason: str | None  # why they passed, if they said
    marked_at: datetime
    still_open: bool = Field(description="Whether the posting is still open on its board today.")
    has_brief: bool = Field(
        description="Whether the person has a brief about this job, or one is being written."
    )
    has_resume: bool = Field(
        description="Whether the person has a resume tailored for it, or one is being written."
    )
    lead: Lead
    updates: list[Update] = Field(
        description="What has happened since they applied, latest first; none for a pass."
    )


class Marks(BaseModel):
    """A page of one kind of the person's marks, newest first, and how many there are in all."""

    marks: list[Mark]
    total: int


def _answer(mark: LeadMark, updates: list[Update], today: RowMapping) -> Mark:
    """The mark as it is read back.

    ``today`` is a row of ``_of_today``, named as the fields are. What else it holds is left out.
    """
    return Mark.model_validate(
        {
            "posting_id": mark.posting_id,
            "kind": mark.kind,
            "reason": mark.reason,
            "marked_at": mark.marked_at,
            **today,
            "lead": mark.lead,
            "updates": updates,
        }
    )


def _of_today(person_id: int) -> Select[*tuple[Any, ...]]:
    """Whether a posting is open, and what is written about its job: what no kept lead says."""
    return select(Posting.closed_at.is_(None).label("still_open"), *has_each_writing(person_id))


async def as_marks_has_it(session: AsyncSession, mark: LeadMark) -> Mark:
    """One mark with its updates and how its job stands today, as ``marks_of`` lists it."""
    updates = await updates_on(session, [mark])
    found = await session.execute(_of_today(mark.person_id).where(Posting.id == mark.posting_id))
    return _answer(mark, updates[mark.id], found.mappings().one())


async def marks_of(
    session: AsyncSession, person_id: int, kind: MarkKind, *, offset: int, limit: int
) -> Marks:
    """The person's marks of one kind, newest first: up to ``limit`` from the ``offset``-th on."""
    theirs = (LeadMark.person_id == person_id, LeadMark.kind == kind)
    total = await session.scalar(select(func.count()).select_from(LeadMark).where(*theirs))
    found = await session.execute(
        _of_today(person_id)
        .add_columns(LeadMark)
        .join(LeadMark, LeadMark.posting_id == Posting.id)
        .where(*theirs)
        .order_by(LeadMark.marked_at.desc(), LeadMark.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = [(today[LeadMark], today) for today in found.mappings()]
    updates = await updates_on(session, [mark for mark, _ in rows])
    marks = [_answer(mark, updates[mark.id], today) for mark, today in rows]
    # Two statements, so a mark made between them could leave the count behind.
    return Marks(marks=marks, total=max(total or 0, offset + len(marks) if marks else 0))
