"""Marking a person's lead, and taking a mark back.

Invariant: a job gets one mark of a person's, however many requests arrive at
once and whichever board's posting each names. Every change takes the person's
own row first, so two of theirs run one after the other.

Two marks can still come to cover one job, when an employer renames a posting
after it was marked so that it reads like another marked one. Each is then
listed and taken back on its own, and the job returns once both are gone.
"""

from datetime import UTC, date, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.leads.listing import address_to_keep, lead_now
from job_board.models import ApplicationUpdate, LeadMark
from job_board.person_row import take_turn
from job_board.postings.duplicates import job_key_of, mark_to_answer_with, marks_of_job
from job_board.table_codes import MarkKind


class MarkedOtherwise(Exception):
    """The person already marked this job, as the other kind, so nothing was changed."""

    def __init__(self, kind: MarkKind) -> None:
        super().__init__(kind)
        self.kind: MarkKind = kind


class MarkedSince(Exception):
    """The mark there was made since the one the undo named, so nothing was changed."""

    def __init__(self, kind: MarkKind) -> None:
        super().__init__(kind)
        self.kind: MarkKind = kind  # of the mark there now


class WouldLoseUpdates(Exception):
    """The mark has more updates than the person was told would go, so nothing was changed."""

    def __init__(self, updates: int) -> None:
        super().__init__(updates)
        self.updates = updates


async def mark_on_job(session: AsyncSession, person_id: int, posting_id: int) -> LeadMark | None:
    """The person's mark, whichever board's posting they made it on."""
    on_the_job = marks_of_job(person_id, job_key_of(person_id, posting_id)).correlate(None)
    found: LeadMark | None = await session.scalar(
        select(LeadMark)
        .where(LeadMark.id.in_(on_the_job))
        .order_by(*mark_to_answer_with(posting_id))
        .limit(1)
    )
    return found


async def mark_lead(
    session: AsyncSession,
    person_id: int,
    posting_id: int,
    kind: MarkKind,
    reason: str | None,
    happened_on: date | None,
) -> LeadMark | None:
    """The person's mark on this posting's job, made now unless there is one. Commits.

    None when the posting is not theirs to act on. A closed one can be marked:
    it may have closed while they were applying. A mark asked for again
    takes the new reason and the new day it happened, each if it is given,
    and everything else of it stays: undoing the mark is how either is taken
    away.
    """
    await take_turn(session, person_id)
    there = await mark_on_job(session, person_id, posting_id)
    if there is not None:
        if there.kind != kind:
            raise MarkedOtherwise(_kind(there))
        there.reason = reason or there.reason
        there.happened_on = happened_on or there.happened_on
        await session.commit()
        return there
    lead = await lead_now(session, person_id, posting_id)
    if lead is None:
        return None
    mark = LeadMark(
        person_id=person_id,
        posting_id=posting_id,
        kind=kind,
        reason=reason,
        happened_on=happened_on,
        lead=lead.model_dump(mode="json") | {"url": address_to_keep(lead)},
    )
    session.add(mark)
    await session.commit()
    return mark


def _kind(mark: LeadMark) -> MarkKind:
    return "applied" if mark.kind == "applied" else "passed"


async def take_back(
    session: AsyncSession,
    person_id: int,
    posting_id: int,
    losing: int,
    marked_at: datetime | None = None,
) -> bool:
    """Remove the person's mark on this posting; False when there is none. Commits.

    ``marked_at`` is when the mark they were shown was made, and a mark made at another
    moment stays. No two on one posting are made at one moment: the first is taken back
    before the second is made. Without it, whichever is there goes.

    The mark's updates go with it, so it stays when it has more than ``losing``, how many
    the person was told of. Only the number is compared: an update that another tab
    removed and one it added in its place count as the same, and the new one goes
    unnoticed.
    """
    await take_turn(session, person_id)
    mark = await session.scalar(
        select(LeadMark).where(LeadMark.person_id == person_id, LeadMark.posting_id == posting_id)
    )
    if mark is None:
        return False
    # In an hour that the clocks of its zone repeat, Python calls a time unequal to the same
    # moment in any other zone. The database answers in its session's zone, so its time is put in
    # UTC first. The page's has an offset and no such hour, and one of the year 1 can fail there.
    if marked_at is not None and mark.marked_at.astimezone(UTC) != marked_at:
        raise MarkedSince(_kind(mark))
    updates = await session.scalar(
        select(func.count())
        .select_from(ApplicationUpdate)
        .where(ApplicationUpdate.mark_id == mark.id)
    )
    if updates is not None and updates > losing:
        raise WouldLoseUpdates(updates)
    await session.execute(delete(LeadMark).where(LeadMark.id == mark.id))
    await session.commit()
    return True
