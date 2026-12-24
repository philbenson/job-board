"""Taking a person's question, ending it, and reading it back: every statement on its table.

Invariant: one question at a time per person, however many arrive at once and in
however many processes. A question is taken in one transaction that holds the
person's own row, so two of theirs run one after the other, and the second finds
the first unfinished.

Invariant: an unfinished question is ended by its run, once. Whatever ends it
first stays, and a run that finds it ended, or gone with its person, has nothing
left to do. One older than any run can be is one whose process died: it reads as
interrupted, blocks nothing, and is written so as the next is taken.

Invariant: the words of a question, its answer and the job it was about are kept
only until the next one is taken. What is left of it after that is when it was
asked, which the day's limit counts, and how it ended, for a day.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import NamedTuple

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import ColumnElement, and_, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.duplicates import rating_read
from job_board.interview.answers import working_key
from job_board.interview.failures import InterviewFailure
from job_board.leads import lead_now
from job_board.marks.saving import take_turn
from job_board.model_key.saved_key import SavedKey
from job_board.models import LeadQuestion, Posting
from job_board.questions.answer import AnswerPart, NamedLead, named_lead
from job_board.questions.limits import QUESTIONS_A_DAY, STALE_AFTER

_A_DAY = timedelta(hours=24)
_ANSWER: TypeAdapter[list[AnswerPart]] = TypeAdapter(list[AnswerPart])


class NoWorkingKey(Exception):
    """The person has no key, or its provider refused it, so nothing was written."""


class NoSuchLead(Exception):
    """The posting the question is about is not one rated for the person."""


class StillAnswering(Exception):
    """The person's last question has a run still going."""


class NoneLeft(Exception):
    """The person has asked as many questions as a day allows."""

    def __init__(self, next_at: datetime) -> None:
        super().__init__(next_at)
        self.next_at = next_at


@dataclass(frozen=True)
class Asked:
    """A question taken, with all that its run needs."""

    id: int
    person_id: int
    question: str = field(repr=False)
    about: int | None  # a posting rated for the person
    key: SavedKey


class LastQuestion(BaseModel):
    """The person's last question, whose words are kept until they ask the next."""

    question: str
    about: NamedLead | None  # the job it was asked about, as it is now
    asked_at: datetime
    running: bool
    answer: list[AnswerPart] | None
    failure: InterviewFailure | None  # why it has no answer, once it stopped running


class Questions(BaseModel):
    """The last question, and how many more may be asked."""

    last: LastQuestion | None
    left: int  # questions that may still be asked, of those in any 24 hours
    a_day: int
    next_at: datetime | None  # when the next may be asked, while none is left


class _Left(NamedTuple):
    questions: int
    next_at: datetime | None


def _unfinished_by_a_dead_run() -> ColumnElement[bool]:
    return and_(
        LeadQuestion.finished_at.is_(None), LeadQuestion.asked_at <= func.now() - STALE_AFTER
    )


async def _left(session: AsyncSession, person_id: int) -> _Left:
    """How many more the person may ask now, by the database's clock."""
    times: Sequence[datetime] = (
        await session.scalars(
            select(LeadQuestion.asked_at)
            .where(LeadQuestion.person_id == person_id, LeadQuestion.asked_at > func.now() - _A_DAY)
            .order_by(LeadQuestion.asked_at.desc())
            .limit(QUESTIONS_A_DAY)
        )
    ).all()
    left = QUESTIONS_A_DAY - len(times)
    return _Left(left, None if left else times[-1] + _A_DAY)


async def take_question(
    session: AsyncSession, person_id: int, question: str, about: int | None
) -> Asked:
    """Takes the question, or raises why it may not be asked, having written nothing. Commits."""
    await take_turn(session, person_id)
    key = await working_key(session, person_id)
    if key is None:
        raise NoWorkingKey
    if about is not None:
        rated = select(rating_read(Posting, person_id)).where(Posting.id == about)
        if await session.scalar(rated) is None:
            raise NoSuchLead

    theirs = LeadQuestion.person_id == person_id
    await session.execute(
        update(LeadQuestion)
        .where(theirs, _unfinished_by_a_dead_run())
        .values(finished_at=func.now(), failure="interrupted")
    )
    running = select(LeadQuestion.id).where(theirs, LeadQuestion.finished_at.is_(None)).limit(1)
    if await session.scalar(running) is not None:
        raise StillAnswering
    left = await _left(session, person_id)
    if left.next_at is not None:
        raise NoneLeft(left.next_at)

    await session.execute(
        delete(LeadQuestion).where(theirs, LeadQuestion.asked_at <= func.now() - _A_DAY)
    )
    await session.execute(
        update(LeadQuestion).where(theirs).values(question=None, answer=None, about_posting_id=None)
    )
    question_id = (
        await session.execute(
            insert(LeadQuestion)
            .values(person_id=person_id, question=question, about_posting_id=about)
            .returning(LeadQuestion.id)
        )
    ).scalar_one()
    await session.commit()
    return Asked(question_id, person_id, question, about, key)


async def is_unfinished(sessionmaker: async_sessionmaker[AsyncSession], question_id: int) -> bool:
    """Whether the question still waits on its run; False once it ended, or went with its person."""
    async with sessionmaker() as session:
        waiting = await session.scalar(
            select(LeadQuestion.finished_at.is_(None)).where(LeadQuestion.id == question_id)
        )
    return waiting is True


async def end_question(
    sessionmaker: async_sessionmaker[AsyncSession],
    question_id: int,
    *,
    answer: list[AnswerPart] | None = None,
    failure: InterviewFailure | None = None,
) -> bool:
    """Ends the question with its answer or its failure; False when there was nothing to end."""
    kept = None if answer is None else _ANSWER.dump_python(answer, mode="json")
    async with sessionmaker() as session, session.begin():
        ended = await session.scalar(
            update(LeadQuestion)
            .where(LeadQuestion.id == question_id, LeadQuestion.finished_at.is_(None))
            .values(finished_at=func.now(), answer=kept, failure=failure)
            .returning(LeadQuestion.id)
        )
    return ended is not None


async def questions_of(session: AsyncSession, person_id: int) -> Questions:
    """What the page shows: the person's last question as it stands, and how many are left."""
    left = await _left(session, person_id)
    row = (
        await session.execute(
            select(LeadQuestion, _unfinished_by_a_dead_run().label("died"))
            .where(LeadQuestion.person_id == person_id)
            .order_by(LeadQuestion.id.desc())
            .limit(1)
        )
    ).one_or_none()
    last = None if row is None else await _as_shown(session, row[0], died=row.died)
    return Questions(last=last, left=left.questions, a_day=QUESTIONS_A_DAY, next_at=left.next_at)


async def _as_shown(session: AsyncSession, row: LeadQuestion, *, died: bool) -> LastQuestion:
    about = None
    if row.about_posting_id is not None:
        about = await lead_now(session, row.person_id, row.about_posting_id)
    return LastQuestion.model_validate(
        {
            "question": row.question,
            "about": None if about is None else named_lead(about),
            "asked_at": row.asked_at,
            "running": row.finished_at is None and not died,
            "answer": row.answer,
            "failure": "interrupted" if died else row.failure,
        }
    )
