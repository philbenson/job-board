"""A person's marks as they are read back: one, or a page of one kind.

Each has its lead as it stood when they made the mark, what has happened since
they applied, and whether the posting is still open.
"""

from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.leads import Lead
from job_board.marks.saving import MarkKind
from job_board.marks.updates import Update, updates_on
from job_board.models import LeadMark, Posting


class Mark(BaseModel):
    """One job the person marked, with its lead as it stood then."""

    posting_id: int
    kind: MarkKind
    reason: str | None  # why they passed, if they said
    marked_at: datetime
    listed: bool = Field(description="Whether the posting is still open on its board today.")
    lead: Lead
    updates: list[Update] = Field(
        description="What has happened since they applied, latest first; none for a pass."
    )


class Marks(BaseModel):
    """A page of one kind of the person's marks, newest first, and how many there are in all."""

    marks: list[Mark]
    total: int


def _answer(mark: LeadMark, updates: list[Update], *, listed: bool) -> Mark:
    return Mark.model_validate(
        {
            "posting_id": mark.posting_id,
            "kind": mark.kind,
            "reason": mark.reason,
            "marked_at": mark.marked_at,
            "listed": listed,
            "lead": mark.lead,
            "updates": updates,
        }
    )


async def as_marks_has_it(session: AsyncSession, mark: LeadMark) -> Mark:
    """One mark with its updates and whether its posting is open, as ``marks_of`` lists it."""
    updates = await updates_on(session, [mark])
    closed_at = await session.scalar(select(Posting.closed_at).where(Posting.id == mark.posting_id))
    return _answer(mark, updates[mark.id], listed=closed_at is None)


async def marks_of(
    session: AsyncSession, person_id: int, kind: MarkKind, *, offset: int, limit: int
) -> Marks:
    """The person's marks of one kind, newest first: up to ``limit`` from the ``offset``-th on."""
    theirs = (LeadMark.person_id == person_id, LeadMark.kind == kind)
    total = await session.scalar(select(func.count()).select_from(LeadMark).where(*theirs))
    found = await session.execute(
        select(LeadMark, Posting.closed_at.is_(None))
        .join(Posting, Posting.id == LeadMark.posting_id)
        .where(*theirs)
        .order_by(LeadMark.marked_at.desc(), LeadMark.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = found.all()
    updates = await updates_on(session, [mark for mark, _ in rows])
    marks = [_answer(mark, updates[mark.id], listed=listed) for mark, listed in rows]
    # Two statements, so a mark made between them could leave the count behind.
    return Marks(marks=marks, total=max(total or 0, offset + len(marks) if marks else 0))
