"""A person's marks as they are read back: one, or a page of one kind."""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import RowMapping, Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.leads.listed_writings import has_each_writing
from job_board.leads.listing import OF_A_NOTE, Lead, beside_the_notes
from job_board.marks.order import LATEST_MARK_FIRST
from job_board.marks.updates import Update, updates_on
from job_board.models import LeadMark, Posting
from job_board.postings.duplicates import keeps_documents
from job_board.table_codes import OWN, MarkKind


class Mark(BaseModel):
    """One job the person marked, with its lead as it stood then. The address of a job that they
    added is the one it has now.
    """

    posting_id: int
    kind: MarkKind
    reason: str | None  # why they passed, if they said
    marked_at: datetime
    happened_on: date | None = Field(
        description="The day they applied or passed, if they gave one: a day, with no time and no "
        "time zone. The mark is listed by it, and otherwise by ``marked_at``."
    )
    still_open: bool = Field(
        description="Whether the service still counts the posting as open today: ``closed_at`` of "
        "a lead says when it closes one. Of a job that the person added, whether they have not "
        "closed it."
    )
    has_brief: bool = Field(
        description="Whether the person has a brief about this job, or one is being written."
    )
    has_resume: bool = Field(
        description="Whether the person has a resume tailored for it, or one is being written."
    )
    own_fit: int | None = Field(
        ge=1,
        le=5,
        description="How well the person says the job fits them, as they say it now. The lead has "
        "what they said on the day of the mark.",
    )
    still_weighing: str | None = Field(
        description="Why the person is still weighing the job, in their words. Null when they are "
        "not."
    )
    noted: bool = Field(description="Whether the person keeps a note beside this job.")
    keeps_documents: bool = Field(
        description="Whether the person keeps documents of their own beside this job."
    )
    lead: Lead
    updates: list[Update] = Field(
        description="What has happened since they applied, latest first; none for a pass."
    )


class Marks(BaseModel):
    """A page of one kind of the person's marks, latest first, and how many there are in all."""

    marks: list[Mark]
    total: int


def _answer(mark: LeadMark, updates: list[Update], today: RowMapping) -> Mark:
    """``today`` is a row of ``_of_today``, named as the fields are. What else it holds is left
    out, but for the address, which a kept lead of the person's own job has none of.
    """
    address = today["address_of_their_own"]
    return Mark.model_validate(
        {
            **today,
            "posting_id": mark.posting_id,
            "kind": mark.kind,
            "reason": mark.reason,
            "marked_at": mark.marked_at,
            "happened_on": mark.happened_on,
            "lead": mark.lead if address is None else {**mark.lead, "url": address},
            "updates": updates,
        }
    )


def _of_today(person_id: int) -> Select[*tuple[Any, ...]]:
    """What no kept lead says of a posting."""
    today = select(
        Posting.closed_at.is_(None).label("still_open"),
        case((Posting.source == OWN, Posting.url)).label("address_of_their_own"),
        *has_each_writing(person_id),
        *OF_A_NOTE,
        keeps_documents(person_id).label("keeps_documents"),
    )
    return beside_the_notes(today.select_from(Posting), person_id)


async def as_marks_has_it(session: AsyncSession, mark: LeadMark) -> Mark | None:
    """One mark, as ``marks_of`` lists it. None when the person has just removed the job, which
    was their own, and the mark with it.
    """
    updates = await updates_on(session, [mark])
    found = await session.execute(_of_today(mark.person_id).where(Posting.id == mark.posting_id))
    today = found.mappings().one_or_none()
    return None if today is None else _answer(mark, updates[mark.id], today)


async def marks_of(
    session: AsyncSession, person_id: int, kind: MarkKind, *, offset: int, limit: int
) -> Marks:
    theirs = (LeadMark.person_id == person_id, LeadMark.kind == kind)
    total = await session.scalar(select(func.count()).select_from(LeadMark).where(*theirs))
    found = await session.execute(
        _of_today(person_id)
        .add_columns(LeadMark)
        .join(LeadMark, LeadMark.posting_id == Posting.id)
        .where(*theirs)
        .order_by(*LATEST_MARK_FIRST)
        .offset(offset)
        .limit(limit)
    )
    rows = found.mappings().all()
    updates = await updates_on(session, [row[LeadMark] for row in rows])
    marks = [_answer(row[LeadMark], updates[row[LeadMark].id], row) for row in rows]
    # Two statements, so a mark made between them could leave the count behind.
    return Marks(marks=marks, total=max(total or 0, offset + len(marks) if marks else 0))
