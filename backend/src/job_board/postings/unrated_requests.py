"""The requests of the last day that brought no rating and may have been billed.

A posting whose text could not be made for its request has a row too, though nothing was
sent: the row is what makes it wait.

They are kept for two reasons. Each counts toward the person's daily limit, since
the provider may have billed it. And where the fault may be the posting's own, that
posting waits a day: asked about again at once, it would be the first of every
batch, and two such postings would keep all the others from ever being rated.
Whether a posting is left to rate therefore depends on this record, which is why it
stands here and not with the code that rates.

So a request has no row when it was refused before the model started on it, for the
key or for a limit. One refused for its posting has a row, which makes the posting
wait. So has every other, even when its rating came after the batch had lost the right
to record it, or could not be written. Two things leave one uncounted: a process killed
while it waited for the answer, and a database that takes neither the rating nor the
row. A rating that was written just as the connection was lost may be counted twice.
"""

from datetime import timedelta

from sqlalchemy import ColumnElement, delete, exists, func, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import InstrumentedAttribute

from job_board.models import UnratedRequest

WINDOW = timedelta(hours=24)  # rolling, so a limit reached late in a day outlasts midnight


async def keep_unrated(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    posting_id: int,
    reason: str,
    *,
    posting_waits: bool,
) -> None:
    async with sessionmaker() as session, session.begin():
        await session.execute(
            insert(UnratedRequest).values(
                person_id=person_id,
                posting_id=posting_id,
                reason=reason,
                posting_waits=posting_waits,
            )
        )


async def forget_older(session: AsyncSession, person_id: int) -> None:
    """Delete the person's rows that count for nothing any more. Their own row is held first."""
    await session.execute(
        delete(UnratedRequest).where(
            UnratedRequest.person_id == person_id, UnratedRequest.asked_at <= func.now() - WINDOW
        )
    )


def waits_a_day(
    person_id: int, posting_id: ColumnElement[int] | InstrumentedAttribute[int]
) -> ColumnElement[bool]:
    """Whether the posting is one the person's batches leave alone for now."""
    return exists().where(
        UnratedRequest.person_id == person_id,
        UnratedRequest.posting_id == posting_id,
        UnratedRequest.posting_waits,
        UnratedRequest.asked_at > func.now() - WINDOW,
    )
