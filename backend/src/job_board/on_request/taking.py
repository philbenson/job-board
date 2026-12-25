"""Taking one thing a person asks a model for, and ending it: the statements every kind shares.

Invariant: one of a kind at a time per person, however many arrive at once and in
however many processes. One is taken in one transaction that holds the person's own
row, so two of theirs run one after the other, and the second finds the first
unfinished.

Invariant: an unfinished one is ended by its run, once. Whatever ends it first
stays, and a run that finds it ended, or gone with its person, has nothing left to
do. One older than any run can be is one whose run is over and could not say so, as
when its process died: it reads as interrupted, blocks nothing, and is written so
as the next is taken.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.duplicates import rating_read
from job_board.marks.saving import take_turn
from job_board.model_key.saved_key import SavedKey
from job_board.models import Posting
from job_board.on_request.readiness import working_key
from job_board.on_request.unfinished import AskedFor, left_by_a_dead_run

A_DAY = timedelta(hours=24)


class NoWorkingKey(Exception):
    """The person has no key, or its provider refused it, so nothing was written."""


class NoSuchLead(Exception):
    """The posting asked about is not one rated for the person."""


class StillRunning(Exception):
    """The person's last one of the kind has a run still going."""


class NoneLeft(Exception):
    """The person has asked for as many of the kind as a day allows."""

    def __init__(self, next_at: datetime) -> None:
        super().__init__(next_at)
        self.next_at = next_at


@dataclass(frozen=True, eq=False)
class Kind:
    """One kind of thing a person asks for: where its rows are, and its limits."""

    table: AskedFor
    named: str  # one of them, as the log names it
    a_day: int  # in any 24 hours, failed ones too, since they may have been paid for
    stale_after: timedelta  # older than any run of one can be

    def of(self, person_id: int) -> ColumnElement[bool]:
        """Whether a row is one of the kind, and this person's."""
        return self.table.person_id == person_id

    def died(self) -> ColumnElement[bool]:
        """Whether a row was left unfinished by a run that is over, as one whose process died."""
        return left_by_a_dead_run(self.table, self.stale_after)


@dataclass(frozen=True)
class Left:
    """How many more of a kind a person may ask for."""

    count: int
    next_at: datetime | None  # when the next may be asked for, while none is left


async def left_today(session: AsyncSession, kind: Kind, person_id: int) -> Left:
    """How many more the person may ask for now, by the database's clock."""
    asked_at = kind.table.asked_at
    times: Sequence[datetime] = (
        await session.scalars(
            select(asked_at)
            .where(kind.of(person_id), asked_at > func.now() - A_DAY)
            .order_by(asked_at.desc())
            .limit(kind.a_day)
        )
    ).all()
    left = kind.a_day - len(times)
    return Left(left, None if left else times[-1] + A_DAY)


async def turn_to_ask(
    session: AsyncSession, kind: Kind, person_id: int, about: int | None
) -> SavedKey:
    """The key to ask on, once the person may ask for one more; raises why they may not.

    Holds the person's row until the transaction ends, so the one asked for is
    written in the same transaction. A refusal is raised before anything is
    committed, so it leaves nothing written.
    """
    await take_turn(session, person_id)
    key = await working_key(session, person_id)
    if key is None:
        raise NoWorkingKey
    if about is not None:
        rated = select(rating_read(Posting, person_id)).where(Posting.id == about)
        if await session.scalar(rated) is None:
            raise NoSuchLead

    theirs = kind.of(person_id)
    await session.execute(
        update(kind.table)
        .where(theirs, kind.died())
        .values(finished_at=func.now(), failure="interrupted")
    )
    running = select(kind.table.id).where(theirs, kind.table.finished_at.is_(None)).limit(1)
    if await session.scalar(running) is not None:
        raise StillRunning
    left = await left_today(session, kind, person_id)
    if left.next_at is not None:
        raise NoneLeft(left.next_at)
    return key


async def is_unfinished(
    sessionmaker: async_sessionmaker[AsyncSession], kind: Kind, asked_id: int
) -> bool:
    """Whether it still waits on its run; False once it ended, or went with its person."""
    async with sessionmaker() as session:
        waiting = await session.scalar(
            select(kind.table.finished_at.is_(None)).where(kind.table.id == asked_id)
        )
    return waiting is True


async def ended_in(session: AsyncSession, kind: Kind, asked_id: int, **kept: Any) -> bool:
    """Ends it with what is kept of it; False when there was nothing to end."""
    ended = await session.scalar(
        update(kind.table)
        .where(kind.table.id == asked_id, kind.table.finished_at.is_(None))
        .values(finished_at=func.now(), **kept)
        .returning(kind.table.id)
    )
    return ended is not None


async def end(
    sessionmaker: async_sessionmaker[AsyncSession], kind: Kind, asked_id: int, **kept: Any
) -> bool:
    """``ended_in``, in a transaction of its own."""
    async with sessionmaker() as session, session.begin():
        return await ended_in(session, kind, asked_id, **kept)
