"""Reading and writing what a person keeps beside a job.

Invariant: two writes of one person's at once run one after the other, since each takes the
person's row first. The later one stands whole, as every write replaces all there was.

A note is found by its job, as a mark is, and stays readable once nothing else makes the job the
person's: a rating that was the only thing they had on it can go, and their own words must not
become out of reach. Two notes can come to cover one job, as two marks can
(``job_board.marks.saving``). Each is then written on its own posting, and answers for it.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_notes.note import NOTHING_KEPT, JobNote
from job_board.models import JobNotes
from job_board.person_row import take_turn
from job_board.postings.duplicates import (
    is_theirs_to_act_on,
    job_key_of,
    note_to_answer_with,
    notes_of_job,
)


async def _kept(session: AsyncSession, person_id: int, posting_id: int) -> JobNotes | None:
    on_the_job = notes_of_job(person_id, job_key_of(person_id, posting_id)).correlate(None)
    found: JobNotes | None = await session.scalar(
        select(JobNotes)
        .where(JobNotes.id.in_(on_the_job))
        .order_by(*note_to_answer_with(posting_id))
        .limit(1)
    )
    return found


def _as_read(kept: JobNotes | None) -> JobNote:
    if kept is None:
        return NOTHING_KEPT
    return JobNote.model_validate(kept, from_attributes=True)


async def note_on_job(session: AsyncSession, person_id: int, posting_id: int) -> JobNote | None:
    """None when the job is not theirs to act on and they have no note on it."""
    kept = await _kept(session, person_id, posting_id)
    if kept is None and not await is_theirs_to_act_on(session, person_id, posting_id):
        return None
    return _as_read(kept)


async def write_note(
    session: AsyncSession, person_id: int, posting_id: int, note: JobNote
) -> JobNote | None:
    """What is kept on the job once ``note`` is written. Commits.

    None as ``note_on_job`` says it. A note that says nothing takes away the one that answered,
    and another on the job, if there is one, then answers.
    """
    await take_turn(session, person_id)
    kept = await _kept(session, person_id, posting_id)
    if kept is None and not await is_theirs_to_act_on(session, person_id, posting_id):
        return None
    if note.says_something():
        if kept is None:
            kept = JobNotes(person_id=person_id, posting_id=posting_id)
            session.add(kept)
        for name, said in note.model_dump(mode="json").items():
            setattr(kept, name, said)
    elif kept is not None:
        await session.delete(kept)
    await session.flush()
    there = _as_read(await _kept(session, person_id, posting_id))
    await session.commit()
    return there
