"""Adding, correcting and removing a job of a person's own, each in one transaction."""

from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks.saving import WouldLoseUpdates
from job_board.marks.updates import count_updates_on
from job_board.person_row import take_turn
from job_board.postings.own import (
    Correction,
    JobToAdd,
    OwnJob,
    add,
    correct,
    is_a_job_of,
    remove,
)


async def add_job(session: AsyncSession, person_id: int, job: JobToAdd) -> OwnJob:
    """This commits."""
    await take_turn(session, person_id)
    added = await add(session, person_id, job)
    await session.commit()
    return added


async def correct_job(
    session: AsyncSession, person_id: int, posting_id: int, correction: Correction
) -> OwnJob | None:
    """This commits. None when it is no job of theirs."""
    await take_turn(session, person_id)
    corrected = await correct(session, person_id, posting_id, correction)
    await session.commit()
    return corrected


async def remove_job(session: AsyncSession, person_id: int, posting_id: int, losing: int) -> bool:
    """Removes the job with all that is on it, and commits. False when it is no job of theirs.

    ``losing`` is how many updates of an application the person was told would go with it. With
    more there, nothing is removed.
    """
    await take_turn(session, person_id)
    if not await is_a_job_of(session, person_id, posting_id):
        return False
    updates = await count_updates_on(session, person_id, posting_id)
    if updates > losing:
        raise WouldLoseUpdates(updates)
    await remove(session, person_id, posting_id)
    await session.commit()
    return True
