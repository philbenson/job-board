"""What a person does with a tailored resume once it is written: change it, or throw it away.

Invariant: a page changes, and throws away, only what it shows. So it names the resume by
its id and by how often it had been changed: one written since, or changed since in
another tab, is left as it is.

Invariant: the person's own text stands beside what was written and never in its place, so
they can go back to it. Nothing checks that text, which is theirs to answer for.

Whoever calls commits.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks.saving import take_turn
from job_board.tailoring.asking import RESUMES, AsShown
from job_board.writings.store import held, progress_of, rewrite, throw_away


class NotAsShown(Exception):
    """What the page shows does not stand: another does, or it was changed, or it is gone."""


class NextUnderWay(Exception):
    """Another is being written, which would replace this one and what is changed in it."""


async def save_edit(
    session: AsyncSession, person_id: int, posting_id: int, shown: AsShown, text: str | None
) -> None:
    """Keeps their own text of the one shown; with None they go back to what was written."""
    document = await held(session, RESUMES, person_id, posting_id)
    if document is None or shown != AsShown.of(document):
        raise NotAsShown
    if (await progress_of(session, RESUMES, person_id, posting_id)).running:
        raise NextUnderWay
    changed = {**document.content, "edited": text, "edits": shown.edits + 1}
    await rewrite(session, document, changed)


async def throw_resume_away(
    session: AsyncSession, person_id: int, posting_id: int, shown: AsShown
) -> None:
    """Throws the one shown away, for good; nothing to do, and no error, when none stands.

    The person's row is taken first. A deletion of their data holds it and comes to the
    earlier rows of the job before this one, the other way round from here: without that row
    PostgreSQL would have to end one of the two.
    """
    await take_turn(session, person_id)
    document = await held(session, RESUMES, person_id, posting_id)
    if document is not None and document.id == shown.resume and shown != AsShown.of(document):
        raise NotAsShown
    if not await throw_away(session, RESUMES, person_id, posting_id, shown.resume):
        raise NotAsShown
