"""One made-up person interviewed by the real graph, its real tools and its own limits.

Nothing here goes through HTTP, and nothing of the interviewer is replaced: a
run makes a row for the person, holds the interview's claim as the web service
would, and answers each question until the interviewer ends or stops. The
person, and with them the profile and every saved step, is deleted after.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel
from langgraph.types import Command
from sqlalchemy import delete, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from job_board.database import make_sessionmaker
from job_board.evaluation.data_set import Row
from job_board.evaluation.marking import filled, mark
from job_board.evaluation.person import MadeUpPerson
from job_board.evaluation.player import Chooser, NoChoice, Player
from job_board.evaluation.profile_fields import expected_fields, found_fields
from job_board.evaluation.report import Case
from job_board.evaluation.settings import MEASURED
from job_board.interview.graph import (
    Context,
    InterviewGraph,
    InterviewState,
    build_interview_graph,
    profile_json,
    start_input,
    thread_config,
)
from job_board.interview.prompt import is_notice
from job_board.interview.saver import interview_saver, saver_pool
from job_board.model_key.key_failures import failure_reason
from job_board.model_runs.run_errors import EmptyReply, ModelDeclined, ReplyCutOff, ReplyTimedOut
from job_board.models import InterviewRow, Person
from job_board.profiles.profile import Profile, profile_of
from job_board.resumes.text_rules import checked_resume_text
from job_board.table_codes import KeyFailure

FINISHED = "finished"
AT_THE_LIMIT = "hit the limit"
FAILED = "failed: "  # followed by the reason, as the service would log it


@dataclass(frozen=True)
class Interviewed:
    """What one interview left: the stored profile, and how it went."""

    profile: Profile
    given: frozenset[str]  # the profile fields the person's answers gave
    filled_early: frozenset[str]  # those that held something before any answer gave them
    questions: int  # how often the person had to answer, the same question again included
    ended: str  # FINISHED, AT_THE_LIMIT, or FAILED and why
    key_failure: KeyFailure | None = None  # set when the key itself failed, for everybody

    @property
    def failed(self) -> bool:
        return self.ended.startswith(FAILED)


@dataclass(frozen=True)
class Interviews:
    """What every interview of a run shares: the graph and the run's own database."""

    graph: InterviewGraph
    sessionmaker: async_sessionmaker[AsyncSession]

    @asynccontextmanager
    async def _person(self) -> AsyncIterator[tuple[int, str, str]]:
        """A row for a made-up person and their claimed interview, deleted at the end."""
        thread_id, run_id = str(uuid.uuid4()), str(uuid.uuid4())
        async with self.sessionmaker() as session, session.begin():
            row = Person(clerk_user_id=f"made-up-{uuid.uuid4()}")
            session.add(row)
            await session.flush()
            person_id = row.id
            session.add(
                InterviewRow(
                    person_id=person_id,
                    thread_id=thread_id,
                    run_id=run_id,
                    running_since=func.now(),
                )
            )
        try:
            yield person_id, thread_id, run_id
        finally:
            async with self.sessionmaker() as session, session.begin():
                await session.execute(delete(Person).where(Person.id == person_id))

    async def interview(
        self, person: MadeUpPerson, interviewer: BaseChatModel, choose: Chooser
    ) -> Interviewed:
        """Interviews ``person`` to the end, or to the first failure.

        A failed request, a reply the interviewer could not use, or a question
        nobody picked an answer to ends the interview there, with what was
        saved still marked; anything else raises.
        """
        player = Player(person, choose)
        questions = 0
        key_failure: KeyFailure | None = None
        filled_early: set[str] = set()
        async with self._person() as (person_id, thread_id, run_id):
            config = thread_config(thread_id)
            context = Context(person_id, run_id, interviewer, self.sessionmaker, MEASURED)

            async def saved() -> Profile:
                async with self.sessionmaker() as session:
                    return await profile_of(session, person_id)

            resume = checked_resume_text(person.resume)  # as the service takes a saved one
            # A first interview: the profile is still empty, and no job was passed on. What the
            # interviewer does with a saved profile or with passes is measured by nothing here.
            shown = await profile_json(self.sessionmaker, person_id)
            step = start_input(resume, shown, passes=())

            async def take_turn(step: InterviewState | Command[str]) -> None:
                # The interviewer saves only while it has its turn, so a look
                # after each one sees a field filled before its answer came.
                await self.graph.ainvoke(step, config, context=context)
                filled_early.update(filled(found_fields(await saved())) - player.given)

            try:
                await take_turn(step)
                while (snapshot := await self.graph.aget_state(config)).next:
                    questions += 1
                    if is_notice(snapshot.values["messages"][-1]):
                        answer = player.say_again()
                    else:
                        answer = await player.answer(snapshot.interrupts[0].value)
                    await take_turn(Command(resume=answer))
                ended = FINISHED if snapshot.values["ended"] == "finished" else AT_THE_LIMIT
            except MEASURED.errors() as error:
                reason, key_failure = failure_reason(MEASURED, error)
                ended = FAILED + reason
            except (ReplyCutOff, ModelDeclined, EmptyReply, ReplyTimedOut) as error:
                ended = FAILED + error.code
            except NoChoice:
                ended = FAILED + "no answer was picked"
            profile = await saved()
        return Interviewed(
            profile, frozenset(player.given), frozenset(filled_early), questions, ended, key_failure
        )


@asynccontextmanager
async def interviews(database_url: str) -> AsyncIterator[Interviews]:
    """The real graph and its saver over the run's own database, its tables made already."""
    engine = create_async_engine(database_url)
    try:
        async with saver_pool(database_url) as pool:
            yield Interviews(
                build_interview_graph(interview_saver(pool)), make_sessionmaker(engine)
            )
    finally:
        await engine.dispose()


def marked(person: MadeUpPerson, interviewed: Interviewed) -> Case:
    """The interview as a line of the report."""
    return Case(
        person.slug,
        mark(
            expected_fields(person),
            found_fields(interviewed.profile),
            interviewed.given,
            interviewed.filled_early,
        ),
        {"questions": interviewed.questions, "ended": interviewed.ended},
    )


def as_row(person: MadeUpPerson) -> Row:
    """The person as a row of the data set, for a reader of it; a run plays them from the files."""
    return Row(
        person.slug,
        {
            "resume": person.resume,
            "answers": [
                {
                    "topic": answer.topic,
                    "about": answer.about,
                    "says": answer.says,
                    "gives": list(answer.gives),
                    "vague_first": answer.vague_first,
                }
                for answer in person.answers
            ],
            "declines": person.declines,
        },
        {
            "profile": person.expected.model_dump(mode="json"),
            "key_words": {
                field: [list(words) for words in items] for field, items in person.key_words.items()
            },
        },
    )
