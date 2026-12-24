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

from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.duplicates import rating_read
from job_board.interview.answers import working_key
from job_board.interview.failures import InterviewFailure
from job_board.leads import lead_now
from job_board.marks.saving import take_turn
from job_board.model_key.saved_key import SavedKey
from job_board.models import LeadQuestion, Posting
from job_board.on_request.taking import (
    A_DAY,
    NoneLeft,
    NoSuchLead,
    NoWorkingKey,
    left_today,
    unfinished_by_a_dead_run,
)
from job_board.questions.answer import AnswerPart, NamedLead, named_lead
from job_board.questions.limits import QUESTIONS_A_DAY

_ANSWER: TypeAdapter[list[AnswerPart]] = TypeAdapter(list[AnswerPart])


class StillAnswering(Exception):
    """The person's last question has a run still going."""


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
        .where(theirs, unfinished_by_a_dead_run())
        .values(finished_at=func.now(), failure="interrupted")
    )
    running = select(LeadQuestion.id).where(theirs, LeadQuestion.finished_at.is_(None)).limit(1)
    if await session.scalar(running) is not None:
        raise StillAnswering
    left = await left_today(session, person_id)
    if left.next_at is not None:
        raise NoneLeft(left.next_at)

    await session.execute(
        delete(LeadQuestion).where(theirs, LeadQuestion.asked_at <= func.now() - A_DAY)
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
    left = await left_today(session, person_id)
    row = (
        await session.execute(
            select(LeadQuestion, unfinished_by_a_dead_run().label("died"))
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
