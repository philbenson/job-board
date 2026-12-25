"""The requests of the last day that asked for a rating and brought none.

They are kept for two reasons. Each counts toward the person's daily limit, since
the provider may have billed it. And where the fault may be the posting's own, that
posting waits a day: asked about again at once, it would be the first of every
batch, and two such postings would keep all the others from ever being rated.

A row is written whatever the request came to: refused, never answered, or answered
after the batch had lost the right to record it. Only a database that will not take
the row leaves one uncounted.
"""

from sqlalchemy import ColumnElement, delete, exists, func, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import InstrumentedAttribute

from job_board.models import UnratedRequest
from job_board.scoring.daily_limit import WINDOW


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
