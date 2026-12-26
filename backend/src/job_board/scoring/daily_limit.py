"""How many more postings a person may have rated now: DAILY_LIMIT in any 24 hours.

It bounds what scoring spends from the person's own key, however often it runs.
So it counts requests and not ratings: each that brought a row in ``scores``, an
unreadable reply's included, and each that brought none and may have been billed,
which ``unrated_requests`` keeps.

Invariant: read under the person's scoring lock, so two batches never both
spend what is left.
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Score, UnratedRequest

DAILY_LIMIT = 100  # four full batches, however many times a day scoring runs
WINDOW = timedelta(hours=24)  # rolling, so a limit reached late in a day outlasts midnight


async def ratings_left(session: AsyncSession, person_id: int) -> int:
    since = func.now() - WINDOW
    answered = select(func.count()).where(Score.person_id == person_id, Score.scored_at > since)
    unrated = select(func.count()).where(
        UnratedRequest.person_id == person_id, UnratedRequest.asked_at > since
    )
    asked = await session.scalar(select(answered.scalar_subquery() + unrated.scalar_subquery()))
    return max(0, DAILY_LIMIT - (asked or 0))
