"""Marking a person's lead, and taking a mark back.

Invariant: a job gets one mark of a person's, however many requests arrive at
once and whichever board's posting each names. Every change takes the person's
own row first, so two of theirs run one after the other and the second finds
what the first wrote; other people's never wait.

Two marks can still come to cover one job, when an employer renames a posting
after it was marked so that it reads like another marked one. Each is then
listed and taken back on its own, and the job returns once both are gone.
"""

from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.duplicates import marks_of_job
from job_board.leads import lead_now
from job_board.models import LeadMark, Person, Posting

MarkKind = Literal["applied", "passed"]


class MarkedOtherwise(Exception):
    """The person already marked this job, as the other kind, so nothing was changed."""

    def __init__(self, kind: MarkKind) -> None:
        super().__init__(kind)
        self.kind: MarkKind = kind


async def _take_turn(session: AsyncSession, person_id: int) -> None:
    """Wait for any other change of this person's marks, and have the next wait for this one."""
    await session.execute(
        select(Person.id).where(Person.id == person_id).with_for_update(key_share=True)
    )


async def mark_lead(
    session: AsyncSession, person_id: int, posting_id: int, kind: MarkKind, reason: str | None
) -> LeadMark | None:
    """The person's mark on this posting's job, made now unless there is one. Commits.

    None when they have no rating of the posting to mark. A closed one can be
    marked: it may have closed while they were applying. A pass asked for again
    takes the reason given last, if one is given, and everything else of it
    stays: undoing the pass is how a reason is taken away.
    """
    await _take_turn(session, person_id)
    there = await session.scalar(
        select(LeadMark)
        .join(Posting, Posting.id == posting_id)
        .where(LeadMark.id.in_(marks_of_job(person_id, Posting.job_key).correlate(Posting)))
        .order_by(LeadMark.id)
        .limit(1)
    )
    if there is not None:
        if there.kind != kind:
            raise MarkedOtherwise("applied" if there.kind == "applied" else "passed")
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


async def take_back(session: AsyncSession, person_id: int, posting_id: int) -> bool:
    """Remove the person's mark on this posting; False when there is none. Commits."""
    await _take_turn(session, person_id)
    taken = await session.scalar(
        delete(LeadMark)
        .where(LeadMark.person_id == person_id, LeadMark.posting_id == posting_id)
        .returning(LeadMark.id)
    )
    await session.commit()
    return taken is not None
