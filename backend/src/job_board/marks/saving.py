"""Marking a person's lead, and taking a mark back.

Invariant: a job gets one mark of a person's, however many requests arrive at
once and whichever board's posting each names. Every change takes the person's
own row first, so two of theirs run one after the other and the second finds
what the first wrote; other people's never wait.

Two marks can still come to cover one job, when an employer renames a posting
after it was marked so that it reads like another marked one. Each is then
listed and taken back on its own, and the job returns once both are gone.
"""

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.duplicates import mark_to_answer_with, marks_of_job
from job_board.leads import lead_now
from job_board.models import ApplicationUpdate, LeadMark, Person, Posting

MarkKind = Literal["applied", "passed"]


class MarkedOtherwise(Exception):
    """The person already marked this job, as the other kind, so nothing was changed."""

    def __init__(self, kind: MarkKind) -> None:
        super().__init__(kind)
        self.kind: MarkKind = kind


class MarkedSince(Exception):
    """The mark there is not the one the undo named, but one made since, so nothing was changed."""

    def __init__(self, kind: MarkKind) -> None:
        super().__init__(kind)
        self.kind: MarkKind = kind  # of the mark there now


class WouldLoseUpdates(Exception):
    """The mark has more updates than the person was told would go, so nothing was changed."""

    def __init__(self, updates: int) -> None:
        super().__init__(updates)
        self.updates = updates  # how many there are


async def take_turn(session: AsyncSession, person_id: int) -> None:
    """Hold the person's own row until the transaction ends, so that whatever else takes it waits.

    A change of a mark or its updates takes it, and so do a link they paste, anything they ask a
    model to write, the keeping of a brief or a tailored resume, the throwing away of a tailored
    resume, and the deletion of their data. So does the reading of what they did about a job
    (``job_board/standing.py``), which waits for a change under way. A star does not.
    """
    await session.execute(
        select(Person.id).where(Person.id == person_id).with_for_update(key_share=True)
    )


async def mark_on_job(session: AsyncSession, person_id: int, posting_id: int) -> LeadMark | None:
    """The person's mark on this posting's job, whichever board's posting they made it on."""
    found: LeadMark | None = await session.scalar(
        select(LeadMark)
        .join(Posting, Posting.id == posting_id)
        .where(LeadMark.id.in_(marks_of_job(person_id, Posting.job_key).correlate(Posting)))
        .order_by(*mark_to_answer_with(posting_id))
        .limit(1)
    )
    return found


async def mark_lead(
    session: AsyncSession, person_id: int, posting_id: int, kind: MarkKind, reason: str | None
) -> LeadMark | None:
    """The person's mark on this posting's job, made now unless there is one. Commits.

    None when they have no rating of the posting to mark. A closed one can be
    marked: it may have closed while they were applying. A pass asked for again
    takes the reason given last, if one is given, and everything else of it
    stays: undoing the pass is how a reason is taken away.
    """
    await take_turn(session, person_id)
    there = await mark_on_job(session, person_id, posting_id)
    if there is not None:
        if there.kind != kind:
            raise MarkedOtherwise(_kind(there))
        there.reason = reason or there.reason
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
        lead=lead.model_dump(mode="json"),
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

    ``marked_at`` is when the mark they were shown was made, and it stays when
    it is another. No two on one posting are made at one moment: the first is
    taken back before the second is made. Without it, whichever is there goes.

    Its updates go with it, so it stays, and all of them, when there are more
    than ``losing``, how many the person was told of. Only the number is
    compared, not which ones they are: an update that another tab removed and
    one it added in its place count as the same, and the new one goes unnoticed.
    """
    await take_turn(session, person_id)
    mark = await session.scalar(
        select(LeadMark).where(LeadMark.person_id == person_id, LeadMark.posting_id == posting_id)
    )
    if mark is None:
        return False
    # The database answers in its session's zone, and in an hour that its clocks
    # repeat, Python calls no time equal to one written another way. The page's
    # has an offset and no such hour, and putting one of the year 1 in UTC can fail.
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
