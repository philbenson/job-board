"""Taking a person's question, ending it, and reading it back.

``job_board.model_runs.asking`` holds a question to one at a time and to its day's
limit, and says when one that nobody ended has no run left.

Invariant: the words of a question, its answer and the job it was about are kept
only until the next one is taken. What is left of it after that is when it was
asked, which the day's limit counts, and how it ended. That goes as another is
asked, once it is a day old.
"""

from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.leads import lead_now
from job_board.model_runs.asking import A_DAY, Kind, end, left_today, turn_to_ask
from job_board.model_runs.one_run import Taken
from job_board.model_runs.run_errors import InterviewFailure
from job_board.models import LeadQuestion
from job_board.questions.answer import AnswerPart, NamedLead, named_lead
from job_board.questions.limits import QUESTIONS_A_DAY, STALE_AFTER

QUESTIONS = Kind(LeadQuestion, "a question", a_day=QUESTIONS_A_DAY, stale_after=STALE_AFTER)
_ANSWER: TypeAdapter[list[AnswerPart]] = TypeAdapter(list[AnswerPart])


@dataclass(frozen=True)
class Asked(Taken):
    """A question taken, with all that its run needs."""

    question: str = field(repr=False)
    about: int | None  # a posting rated for the person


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
    key = await turn_to_ask(session, QUESTIONS, person_id, about)
    theirs = QUESTIONS.of(person_id)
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
    return Asked(question_id, person_id, key, question, about)


async def end_question(
    sessionmaker: async_sessionmaker[AsyncSession],
    question_id: int,
    *,
    answer: list[AnswerPart] | None = None,
    failure: InterviewFailure | None = None,
) -> bool:
    """Ends the question with its answer or its failure; False when there was nothing to end."""
    kept = None if answer is None else _ANSWER.dump_python(answer, mode="json")
    return await end(sessionmaker, QUESTIONS, question_id, answer=kept, failure=failure)


async def questions_of(session: AsyncSession, person_id: int) -> Questions:
    """What the page shows: the person's last question as it stands, and how many are left."""
    left = await left_today(session, QUESTIONS, person_id)
    row = (
        await session.execute(
            select(LeadQuestion, QUESTIONS.died().label("died"))
            .where(QUESTIONS.of(person_id))
            .order_by(LeadQuestion.id.desc())
            .limit(1)
        )
    ).one_or_none()
    last = None if row is None else await _as_shown(session, row[0], died=row.died)
    return Questions(last=last, left=left.count, a_day=QUESTIONS_A_DAY, next_at=left.next_at)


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
