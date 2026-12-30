"""The requests of the last day that brought no rating and may have been billed.

Each counts toward the person's daily limit. Where the fault may be the posting's own,
the posting also waits a day: asked about again at once, it would be the first of every
batch, and two such postings would keep all the others from ever being rated. A posting
whose text could not be made has a row too, though nothing was sent, so that it waits.

A request refused before the model started on it, for the key or for a limit, has no
row. Every other has one, even when its rating came after the batch had lost the right to
record it, or could not be written. A request goes uncounted when the process is killed or
cancelled (Ctrl-C of the scoring command) before the rating or the row is committed, when
the database takes neither, and when the person removed the job, which takes its rows with
it. A rating that was written just as the connection was lost may be counted twice.
"""

from datetime import timedelta

from sqlalchemy import ColumnElement, delete, exists, func, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import InstrumentedAttribute

from job_board.models import UnratedRequest
from job_board.postings.reading import is_there_to_stay

WINDOW = timedelta(hours=24)  # rolling, not a calendar day


async def keep_unrated(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    posting_id: int,
    reason: str,
    *,
    posting_waits: bool,
) -> None:
    """Keeps nothing of a posting that is there no longer."""
    async with sessionmaker() as session, session.begin():
        if not await is_there_to_stay(session, posting_id):
            return
        await session.execute(
            insert(UnratedRequest).values(
                person_id=person_id,
                posting_id=posting_id,
                reason=reason,
                posting_waits=posting_waits,
            )
        )


async def forget_older(session: AsyncSession, person_id: int) -> None:
    """Delete those that left the window.

    The caller has taken its turn at the person's own row (``person_row.take_turn``), or this
    and a deletion of the person could each wait for a row that the other holds.
    """
    await session.execute(
        delete(UnratedRequest).where(
            UnratedRequest.person_id == person_id, UnratedRequest.asked_at <= func.now() - WINDOW
        )
    )


def waits_a_day(
    person_id: int, posting_id: ColumnElement[int] | InstrumentedAttribute[int]
) -> ColumnElement[bool]:
    return exists().where(
        UnratedRequest.person_id == person_id,
        UnratedRequest.posting_id == posting_id,
        UnratedRequest.posting_waits,
        UnratedRequest.asked_at > func.now() - WINDOW,
    )
