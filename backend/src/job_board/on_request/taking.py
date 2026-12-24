"""Whether a person may ask for one more, and whether what they asked for still waits."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.models import LeadQuestion
from job_board.questions.limits import QUESTIONS_A_DAY, STALE_AFTER

A_DAY = timedelta(hours=24)


class NoWorkingKey(Exception):
    """The person has no key, or its provider refused it, so nothing was written."""


class NoSuchLead(Exception):
    """The posting the question is about is not one rated for the person."""


class NoneLeft(Exception):
    """The person has asked as many questions as a day allows."""

    def __init__(self, next_at: datetime) -> None:
        super().__init__(next_at)
        self.next_at = next_at


class Left(NamedTuple):
    questions: int
    next_at: datetime | None


def unfinished_by_a_dead_run() -> ColumnElement[bool]:
    return and_(
        LeadQuestion.finished_at.is_(None), LeadQuestion.asked_at <= func.now() - STALE_AFTER
    )


async def left_today(session: AsyncSession, person_id: int) -> Left:
    """How many more the person may ask now, by the database's clock."""
    times: Sequence[datetime] = (
        await session.scalars(
            select(LeadQuestion.asked_at)
            .where(LeadQuestion.person_id == person_id, LeadQuestion.asked_at > func.now() - A_DAY)
            .order_by(LeadQuestion.asked_at.desc())
            .limit(QUESTIONS_A_DAY)
        )
    ).all()
    left = QUESTIONS_A_DAY - len(times)
    return Left(left, None if left else times[-1] + A_DAY)


async def is_unfinished(sessionmaker: async_sessionmaker[AsyncSession], question_id: int) -> bool:
    """Whether the question still waits on its run; False once it ended, or went with its person."""
    async with sessionmaker() as session:
        waiting = await session.scalar(
            select(LeadQuestion.finished_at.is_(None)).where(LeadQuestion.id == question_id)
        )
    return waiting is True
