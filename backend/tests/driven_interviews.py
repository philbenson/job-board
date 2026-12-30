"""An interview on the graph itself, driven one step at a time, with no service around it.

Each person has an interview row holding a live claim, and is removed after the test with
every step the saver kept of it.
"""

import secrets
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.messages.tool import invalid_tool_call
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, StateSnapshot
from scripted_model import Hold, ScriptedModel, scripted
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_board.database import make_sessionmaker
from job_board.interview.graph import (
    Context,
    InterviewGraph,
    build_interview_graph,
    profile_json,
    start_input,
)
from job_board.interview.saver import SaverPool, interview_saver, saver_pool
from job_board.model_key.saved_key import SavedKey
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.provider import Provider

RESUME = "Staff engineer at Example Co since 2019, writing Python and Go."
FIRST_QUESTION = "Your resume shows staff work in Python and Go. Which titles are you after?"
GAPS = {"apply_with": ["Kubernetes"], "trade_offs": []}


@dataclass(frozen=True)
class Interviewee:
    person_id: int
    thread_id: str
    run_id: str

    @property
    def config(self) -> RunnableConfig:
        return {"configurable": {"thread_id": self.thread_id}}


@pytest.fixture
async def engine(migrated_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated_database_url)
    yield engine
    await engine.dispose()


@pytest.fixture
def sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return make_sessionmaker(engine)


@pytest.fixture
async def pool(migrated_database_url: str) -> AsyncIterator[SaverPool]:
    async with saver_pool(migrated_database_url) as pool:
        yield pool


@pytest.fixture
async def graph(pool: SaverPool) -> InterviewGraph:
    # The saver takes the running loop when it is built.
    return build_interview_graph(interview_saver(pool))


async def add_interviewee(engine: AsyncEngine) -> Interviewee:
    """A person whose interview row holds a live claim, by a run of this test's."""
    who = Interviewee(0, str(uuid.uuid4()), str(uuid.uuid4()))
    async with engine.begin() as connection:
        person: int = (
            await connection.execute(
                text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
                {"user": f"user_{secrets.token_hex(12)}"},
            )
        ).scalar_one()
        await connection.execute(
            text(
                "INSERT INTO interviews (person_id, thread_id, run_id, running_since) "
                "VALUES (:person, :thread, :run, now())"
            ),
            {"person": person, "thread": who.thread_id, "run": who.run_id},
        )
    return Interviewee(person, who.thread_id, who.run_id)


async def save_key(engine: AsyncEngine, who: Interviewee, sealed: bytes) -> SavedKey:
    """The person's key from now on, in place of any other."""
    async with engine.begin() as connection:
        await connection.execute(
            text("DELETE FROM model_keys WHERE person_id = :id"), {"id": who.person_id}
        )
        saved_at = await connection.scalar(
            text(
                "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at) "
                "VALUES (:id, 'anthropic', :sealed, '0000', now()) RETURNING checked_at"
            ),
            {"id": who.person_id, "sealed": sealed},
        )
    assert isinstance(saved_at, datetime)
    return SavedKey(ANTHROPIC, sealed, saved_at)


async def remove(engine: AsyncEngine, who: Interviewee) -> None:
    async with engine.begin() as connection:  # the interview and its steps go with the person
        await connection.execute(text("DELETE FROM people WHERE id = :id"), {"id": who.person_id})


@pytest.fixture
async def someone(engine: AsyncEngine) -> AsyncIterator[Interviewee]:
    who = await add_interviewee(engine)
    yield who
    await remove(engine, who)


@pytest.fixture
async def someone_else(engine: AsyncEngine) -> AsyncIterator[Interviewee]:
    who = await add_interviewee(engine)
    yield who
    await remove(engine, who)


@dataclass
class Run:
    """One interview driven the way the service drives it, one invocation at a time."""

    graph: InterviewGraph
    who: Interviewee
    model: ScriptedModel
    sessionmaker: async_sessionmaker[AsyncSession]
    provider: Provider = ANTHROPIC
    key: SavedKey | None = None

    @property
    def context(self) -> Context:
        return Context(
            self.who.person_id,
            self.who.run_id,
            self.model,
            self.sessionmaker,
            self.provider,
            key=self.key,
        )

    async def start(self) -> None:
        shown = await profile_json(self.sessionmaker, self.who.person_id)
        await self.graph.ainvoke(start_input(RESUME, shown), self.who.config, context=self.context)

    async def answer(self, answer: str) -> None:
        await self.graph.ainvoke(Command(resume=answer), self.who.config, context=self.context)

    async def snapshot(self) -> StateSnapshot:
        return await self.graph.aget_state(self.who.config)

    async def messages(self) -> list[BaseMessage]:
        messages: list[BaseMessage] = (await self.snapshot()).values["messages"]
        return messages

    async def question(self) -> str | None:
        snapshot = await self.snapshot()
        if snapshot.next != ("ask",):
            return None
        question: str = snapshot.tasks[0].interrupts[0].value
        return question


@pytest.fixture
def interview(
    graph: InterviewGraph, someone: Interviewee, sessionmaker: async_sessionmaker[AsyncSession]
) -> Run:
    return Run(graph, someone, scripted(), sessionmaker)


def script(run: Run, *replies: AIMessage | BaseException | Hold) -> None:
    run.model.script.extend(replies)


async def document_of(engine: AsyncEngine, person_id: int) -> Any:
    async with engine.connect() as connection:
        return await connection.scalar(
            text("SELECT document FROM profiles WHERE person_id = :person"), {"person": person_id}
        )


def dumped(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    return [message.model_dump() for message in messages]


def with_an_unread_call(reply: AIMessage, name: str) -> AIMessage:
    """The reply, with one more call whose input ended in the middle."""
    unread = invalid_tool_call(name=name, args='{"floor_usd": 12', id="toolu_unread")
    return reply.model_copy(update={"invalid_tool_calls": [unread]})
