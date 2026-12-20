"""What happened after a person applied: dated updates on one of their applications.

Invariant: only a mark of kind ``applied``, and the person's own, has updates.
Every change takes the person's turn first (``take_turn`` in
``job_board.marks.saving``), so an application never holds more than
``MAX_UPDATES`` however many requests arrive at once, and an undo counts the
updates there are while none can be written.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks.saving import take_turn
from job_board.models import ApplicationUpdate, LeadMark
from job_board.profile_rules import checked_text

Stage = Literal[
    "heard-back",
    "recruiter-screen",
    "interview",
    "final-round",
    "offer",
    "rejected",
    "withdrew",
    "no-response",
]

MAX_NOTE_LENGTH = 500  # who it was with and what is next, not a diary
MAX_UPDATES = 50  # far past any hiring process, and a page of marks carries them all
EARLIEST_DAY = date(2000, 1, 1)  # no one tracks an older application; a short year is a slip
FIRST_TO_START_A_DAY = timezone(timedelta(hours=14))  # no place on Earth is further ahead

# The order updates are shown in, and the first is the application's latest stage.
LATEST_FIRST = (
    ApplicationUpdate.happened_on.desc(),
    ApplicationUpdate.written_at.desc(),
    ApplicationUpdate.id.desc(),
)


class NoSuchMark(Exception):
    """The person has not marked this posting as applied for."""


class NoSuchUpdate(Exception):
    """The application has no such update."""


class TooManyUpdates(Exception):
    """The application holds all the updates it can, so nothing was added."""


def today_somewhere(now: datetime) -> date:
    """The latest date it is anywhere: the service is not told where a person is."""
    return now.astimezone(FIRST_TO_START_A_DAY).date()


def _day_that_can_be(day: date) -> date:
    if day < EARLIEST_DAY:
        raise PydanticCustomError(
            "day_too_early", "The day cannot be before January 1, 2000: type the year in full"
        )
    if day > today_somewhere(datetime.now(UTC)):
        raise PydanticCustomError(
            "day_to_come", "The day cannot be after today: add an update once it has happened"
        )
    return day


class UpdateToWrite(BaseModel):
    """The body that adds an update, or takes the place of all that one says."""

    model_config = ConfigDict(extra="forbid")

    happened_on: Annotated[date, AfterValidator(_day_that_can_be)]
    stage: Stage
    note: Annotated[str, AfterValidator(checked_text("a note", MAX_NOTE_LENGTH))] | None = None


class Update(BaseModel):
    """One thing that happened after the person applied."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    happened_on: date = Field(description="A day, with no time and no time zone.")
    stage: Stage
    note: str | None
    written_at: datetime


async def updates_on(session: AsyncSession, marks: Sequence[LeadMark]) -> dict[int, list[Update]]:
    """The updates on each of these marks, by the mark's id, in one statement for them all."""
    found: dict[int, list[Update]] = defaultdict(list)
    applications = [mark.id for mark in marks if mark.kind == "applied"]
    if applications:
        rows = await session.scalars(
            select(ApplicationUpdate)
            .where(ApplicationUpdate.mark_id.in_(applications))
            .order_by(*LATEST_FIRST)
        )
        for row in rows:
            found[row.mark_id].append(Update.model_validate(row))
    return found


async def _application(session: AsyncSession, person_id: int, posting_id: int) -> int:
    """The id of the person's mark that says they applied for this posting."""
    mark = await session.scalar(
        select(LeadMark.id).where(
            LeadMark.person_id == person_id,
            LeadMark.posting_id == posting_id,
            LeadMark.kind == "applied",
        )
    )
    if mark is None:
        raise NoSuchMark
    return mark


async def add_update(
    session: AsyncSession, person_id: int, posting_id: int, to_write: UpdateToWrite
) -> Update:
    """Add one update to the person's application for this posting. Commits."""
    await take_turn(session, person_id)
    mark = await _application(session, person_id, posting_id)
    there = await session.scalar(
        select(func.count()).select_from(ApplicationUpdate).where(ApplicationUpdate.mark_id == mark)
    )
    if (there or 0) >= MAX_UPDATES:
        raise TooManyUpdates
    added = ApplicationUpdate(mark_id=mark, **to_write.model_dump())
    session.add(added)
    await session.commit()
    return Update.model_validate(added)


async def correct_update(
    session: AsyncSession, person_id: int, posting_id: int, update_id: int, to_write: UpdateToWrite
) -> Update:
    """Replace the day, stage and note of one update, and not when it was written. Commits.

    The last one to save wins: a correction made somewhere else since the
    person read the update is replaced, whatever it changed.
    """
    await take_turn(session, person_id)
    mark = await _application(session, person_id, posting_id)
    there = await session.scalar(
        select(ApplicationUpdate).where(
            ApplicationUpdate.id == update_id, ApplicationUpdate.mark_id == mark
        )
    )
    if there is None:
        raise NoSuchUpdate
    there.happened_on = to_write.happened_on
    there.stage = to_write.stage
    there.note = to_write.note
    await session.commit()
    return Update.model_validate(there)


async def remove_update(
    session: AsyncSession, person_id: int, posting_id: int, update_id: int
) -> None:
    """Remove one update from the person's application for this posting. Commits."""
    await take_turn(session, person_id)
    mark = await _application(session, person_id, posting_id)
    removed = await session.scalar(
        delete(ApplicationUpdate)
        .where(ApplicationUpdate.id == update_id, ApplicationUpdate.mark_id == mark)
        .returning(ApplicationUpdate.id)
    )
    if removed is None:
        raise NoSuchUpdate
    await session.commit()
