"""How many more postings a person may have rated now: DAILY_LIMIT in any 24 hours.

It bounds what scoring spends from the person's own key, however often it runs.
The count is of their rows in ``scores``, an unreadable reply's included, since
that was paid for too. A request with no row is not counted, though it may have
been paid for: one that got no answer, or whose reply was lost before it was
recorded. A batch passes over one with no answer, and the next such request or
lost reply ends it, so there are at most two to a run.

Invariant: read under the person's scoring lock, so two batches never both
spend what is left.
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Score

DAILY_LIMIT = 100  # four full batches, however many times a day scoring runs
WINDOW = timedelta(hours=24)  # rolling, so a limit reached late in a day outlasts midnight


async def ratings_left(session: AsyncSession, person_id: int) -> int:
    answered = await session.scalar(
        select(func.count()).where(
            Score.person_id == person_id, Score.scored_at > func.now() - WINDOW
        )
    )
    return max(0, DAILY_LIMIT - (answered or 0))
