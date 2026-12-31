"""How many more postings a person may have rated now: DAILY_LIMIT in any 24 hours.

It bounds what scoring spends from the person's own key, so it counts requests and not
ratings: each that brought a row in ``scores``, an unreadable reply's included, and each that
brought none and may have been billed, which ``unrated_requests`` keeps. One that brought a
row counts from when its posting was read, just before it was asked. Removing a job of the
person's own takes its rows and so gives back their places. It is their own bill that the
limit guards, and ``model_usage`` still counts each reply.

Invariant: read under the person's scoring lock, so two batches never both
spend what is left.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Score, UnratedRequest
from job_board.postings.unrated_requests import WINDOW

DAILY_LIMIT = 100  # four full batches


async def ratings_left(session: AsyncSession, person_id: int) -> int:
    since = func.now() - WINDOW
    answered = select(func.count()).where(Score.person_id == person_id, Score.scored_at > since)
    unrated = select(func.count()).where(
        UnratedRequest.person_id == person_id, UnratedRequest.asked_at > since
    )
    asked = await session.scalar(select(answered.scalar_subquery() + unrated.scalar_subquery()))
    return max(0, DAILY_LIMIT - (asked or 0))
