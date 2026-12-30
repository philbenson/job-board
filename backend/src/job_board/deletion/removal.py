"""Remove everything the service keeps of one person.

The person's row goes, and every other row of theirs with it, by foreign keys that
cascade. The jobs that they added go first, by the module that removes one
(``postings/own.py``), since what is on a job holds it. Which boards their links named is
written down in the same transaction, without the person, for the fetcher.

Invariant: once ``delete_everything_of`` has returned, no row of the person's is left, and
none can be written after: a write that comes late waits for this to end and is refused by
its foreign key (see ``job_board.web.writes_after_deletion``).

Invariant: each deletion whose commit was answered leaves one line in the log, with the
person's number and nothing else of them. If the connection breaks before the answer, the
person may be deleted with no line. A database put back from a backup holds them again.
Comparing it with the one it replaces shows whom to delete once more, and the line does
where that one can no longer tell.

Work of theirs under way can end in a deadlock with this: the interview saver's pruning
deletes from its tables in the reverse of the order the cascade does, so each may hold a
row that the other waits for. PostgreSQL then ends one of the two. When that is this one
nothing is lost, and it starts over.

Beside that line and the boards' names, one thing outlives the rows, in the service's memory
alone: the times of the person's key checks in the last hour (see
``model_key/check_limits.py``).
"""

import logging

from psycopg.errors import DeadlockDetected
from sqlalchemy import delete, func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import LeftBoard, PastedLink, Person
from job_board.postings.own import remove_all_of

# A person has one interview, which prunes once a run, so a second try is already rare.
TRIES = 3

log = logging.getLogger(__name__)


class StillBeingSaved(Exception):
    """Nothing was deleted: each try ended in a deadlock with work of the person's."""


async def delete_everything_of(session: AsyncSession, person_id: int) -> bool:
    """Delete the person and commit. False when nobody has that number, or nobody has any more."""
    for _ in range(TRIES):
        try:
            removed = await _remove_person(session, person_id)
        except OperationalError as error:
            # A deadlock is the one refusal here that another try may mend: a serialization
            # failure needs a stricter isolation level than the engine's, and no lock here
            # is waited for with a limit.
            if not isinstance(error.orig, DeadlockDetected):
                raise
            await session.rollback()
            continue
        if removed:
            log.info("person %d: data deleted", person_id)
        return removed
    raise StillBeingSaved


async def _remove_person(session: AsyncSession, person_id: int) -> bool:
    # Locked first, so that no link is added between the reading of its boards and the delete.
    there = await session.scalar(select(Person.id).where(Person.id == person_id).with_for_update())
    if there is not None:
        await _keep_the_boards(session, person_id)
        await remove_all_of(session, person_id)
        await session.execute(delete(Person).where(Person.id == person_id))
    await session.commit()
    return there is not None


async def _keep_the_boards(session: AsyncSession, person_id: int) -> None:
    """Write down each board the person's links name, so that the fetcher can still close it.

    The fetcher closes a board once its last link went, unless a reading that started more
    than a day later shows that the settings name the board too (``leftByLinks`` in
    ``fetcher/internal/store/links.go``). The day is for a run already under way as it went.

    So each board stands for their links to it as if the live ones were removed now, and
    keeps when the last of them went. A board that someone else's live link names is written
    as well, since two people who delete at once each see the other's. That link keeps it
    open for as long as it lives.

    Only the day is kept, as the midnight in UTC that ends it. The moment itself would be the
    same for all of a person's boards and for nobody else's, and so would tell which boards
    were one person's. The day's start would be too early: a run under way as they leave late
    in the evening can read the board more than a day after it, and the board would then stay
    open for good.
    """
    last_went = func.max(func.coalesce(PastedLink.removed_at, func.now()))
    named = (
        select(
            PastedLink.source,
            PastedLink.board,
            # A day, not 24 hours, would be an hour off where the database's own time
            # zone changes its clocks.
            func.date_trunc("day", last_went, "UTC") + literal_column("interval '24 hours'"),
        )
        .where(PastedLink.person_id == person_id)
        .group_by(PastedLink.source, PastedLink.board)
        # In one order, so that two deletions never wait for each other's rows.
        .order_by(PastedLink.source, PastedLink.board)
    )
    kept = insert(LeftBoard).from_select(["source", "board", "left_at"], named)
    await session.execute(
        kept.on_conflict_do_update(
            index_elements=[LeftBoard.source, LeftBoard.board],
            set_={"left_at": func.greatest(LeftBoard.left_at, kept.excluded.left_at)},
        )
    )
