"""Counting what a request on a person's key came to: which replies count, as what, and no harm.

What the batches and the interview count of their own requests is in their own
tests; here is what ``counted`` promises whoever wraps a request in it.
"""

import asyncio
import logging
import re
import secrets
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anthropic
import pytest
from canned_anthropic import canned_anthropic, error, message
from langchain_core.messages import AIMessage
from resume_service import run
from scripted_model import scripted
from silent_database import database_that_can_fall_silent
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from usage_rows import KINDS, METADATA, REPORTED, counted_for, of_calls, reporting
from waiting_sessions import another_connection, until_waiting
from with_anthropic import anthropic_interviewer

from job_board.database import make_engine, make_sessionmaker
from job_board.logging_setup import LOGGER_NAME
from job_board.providers.anthropic import ANTHROPIC
from job_board.usage import counting
from job_board.usage.counting import counted

type Sessions = async_sessionmaker[AsyncSession]

SOURCE = Path(counting.__file__).parents[1]
MODEL = "a-model"
PROVIDER = replace(ANTHROPIC, model=MODEL)
SAID = "reply-sentinel-4c1d"  # no log line may hold it


def new_key() -> str:
    return f"sk-ant-api03-{secrets.token_urlsafe(48)}"


@pytest.fixture
async def sessions(migrated_database_url: str) -> AsyncIterator[Sessions]:
    engine = make_engine(migrated_database_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


@pytest.fixture
def person(migrated_database_url: str) -> Iterator[int]:
    (row,) = run(
        migrated_database_url,
        "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id",
        user=f"user_{secrets.token_hex(12)}",
    )
    yield row.id
    delete(migrated_database_url, row.id)


def delete(database_url: str, person: int) -> None:
    run(database_url, "DELETE FROM people WHERE id = :person", person=person)


async def ask(sessions: Sessions, person: int) -> str:
    """One counted request, answered by a scripted reply that says what it came to."""
    model = scripted(AIMessage(SAID, usage_metadata=METADATA))
    async with counted(sessions, person, "scoring", PROVIDER):
        reply = await model.ainvoke("Rate this.")
    return reply.text


def given_up(person: int) -> str:
    return (
        f"person {person}: what a request for scoring came to may be missing from the counts: "
        "TimeoutError"
    )


async def what_was_left_ends() -> None:
    """Returns once no other task runs, so a write that was given up has done all it will.

    None may end in a failure of its own: a closing event loop logs each one it
    finds, with its text.
    """
    async with asyncio.timeout(10):
        while others := asyncio.all_tasks() - {asyncio.current_task()}:
            ended, _ = await asyncio.wait(others)
            assert not [one for one in ended if not one.cancelled() and one.exception()]


@pytest.mark.parametrize(
    ("usage", "kinds"),
    [
        (REPORTED, KINDS),
        (
            {
                **REPORTED,
                "cache_creation": {
                    "ephemeral_5m_input_tokens": 230,
                    "ephemeral_1h_input_tokens": 0,
                },
            },
            KINDS,
        ),
        ({"input_tokens": 7, "output_tokens": 41}, (7, 0, 0, 41)),
    ],
    ids=["writes in one count", "writes by lifetime too", "no cache"],
)
async def test_each_token_of_a_real_reply_is_counted_once_as_its_own_kind(
    migrated_database_url: str,
    sessions: Sessions,
    person: int,
    usage: dict[str, Any],
    kinds: tuple[int, ...],
) -> None:
    with canned_anthropic(reporting(message("Hello."), usage)) as server:
        async with (
            anthropic_interviewer(new_key(), base_url=server.url) as model,
            counted(sessions, person, "interview", PROVIDER),
        ):
            await model.ainvoke("Hello?")

    # By the name the code asked for, whatever model the reply says it is.
    assert counted_for(migrated_database_url, person) == {("interview", MODEL): (1, *kinds)}


@pytest.mark.parametrize(
    ("named", "told"),
    [
        (None, None),
        (MODEL, None),
        (f"{MODEL}-2026-11-18", None),
        (f"{MODEL}-002", None),
        (f"{MODEL}-lite", f"{MODEL}-lite"),
        ("another-model", "another-model"),
        (SAID + " and more", "something that is no name"),
        ([SAID], "something that is no name"),
    ],
)
async def test_a_reply_of_another_model_than_the_one_asked_for_is_told_of_by_the_names_alone(
    sessions: Sessions,
    person: int,
    caplog: pytest.LogCaptureFixture,
    named: object,
    told: str | None,
) -> None:
    model = scripted(AIMessage(SAID, response_metadata={"model_name": named}))
    async with counted(sessions, person, "scoring", PROVIDER):
        await model.ainvoke("Rate this.")
    lines = [] if told is None else [f"Anthropic answered for {MODEL} with {told}"]
    assert caplog.messages == lines


async def test_a_request_that_failed_and_a_reply_that_reports_nothing_write_nothing(
    migrated_database_url: str, sessions: Sessions, person: int
) -> None:
    with canned_anthropic(error(529, "overloaded_error")) as server:
        async with anthropic_interviewer(new_key(), base_url=server.url) as model:
            with pytest.raises(anthropic.APIStatusError):
                async with counted(sessions, person, "interview", PROVIDER):
                    await model.ainvoke("Hello?")
    async with counted(sessions, person, "interview", PROVIDER):
        await scripted(AIMessage("Hello.")).ainvoke("Hello?")

    assert counted_for(migrated_database_url, person) == {}


async def test_requests_at_once_add_up_and_each_purpose_has_its_own_counts(
    migrated_database_url: str, sessions: Sessions, person: int
) -> None:
    async def ask_for_the_interview() -> None:
        async with counted(sessions, person, "interview", PROVIDER):
            await scripted(AIMessage("Hello.", usage_metadata=METADATA)).ainvoke("Hello?")

    await asyncio.gather(*(ask(sessions, person) for _ in range(8)), ask_for_the_interview())

    assert counted_for(migrated_database_url, person) == {
        ("scoring", MODEL): of_calls(8),
        ("interview", MODEL): of_calls(1),
    }


async def test_a_reply_is_counted_whatever_its_caller_raises_after_it(
    migrated_database_url: str, sessions: Sessions, person: int
) -> None:
    with pytest.raises(LookupError, match="after the reply"):
        async with counted(sessions, person, "scoring", PROVIDER):
            await scripted(AIMessage(SAID, usage_metadata=METADATA)).ainvoke("Rate this.")
            raise LookupError("after the reply")

    assert counted_for(migrated_database_url, person) == {("scoring", MODEL): of_calls(1)}


async def test_the_day_is_utcs_whatever_the_databases_own_clock_says(
    migrated_database_url: str, person: int
) -> None:
    # Whichever of the two is on another day than UTC at this hour.
    elsewhere = "Pacific/Kiritimati" if datetime.now(UTC).hour >= 12 else "Etc/GMT+12"
    engine = create_async_engine(
        migrated_database_url, connect_args={"options": f"-c timezone={elsewhere}"}
    )
    await ask(make_sessionmaker(engine), person)
    await engine.dispose()

    (row,) = run(
        migrated_database_url,
        "SELECT day = (now() AT TIME ZONE 'UTC')::date AS today FROM model_usage "
        "WHERE person_id = :person",
        person=person,
    )
    assert row.today


# What counting never costs


async def test_a_count_that_cannot_be_written_is_one_warning_by_kind_and_the_work_goes_on(
    migrated_database_url: str, closed_port: int, caplog: pytest.LogCaptureFixture
) -> None:
    engine = make_engine(make_url(migrated_database_url).set(port=closed_port))
    assert await ask(make_sessionmaker(engine), 7) == SAID
    await engine.dispose()

    [line] = [record for record in caplog.records if record.name.startswith(LOGGER_NAME)]
    assert line.levelno == logging.WARNING
    assert line.getMessage() == (
        "person 7: what a request for scoring came to may be missing from the counts: "
        "OperationalError"
    )
    assert SAID not in caplog.text


async def test_a_count_the_database_holds_up_is_given_up_in_time(
    migrated_database_url: str,
    sessions: Sessions,
    person: int,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await ask(sessions, person)
    monkeypatch.setattr(counting, "WRITE_SECONDS", 0.1)
    with another_connection(migrated_database_url) as holder:
        holder.execute(text("SELECT 1 FROM model_usage FOR UPDATE"))
        async with asyncio.timeout(5):
            assert await ask(sessions, person) == SAID
    await what_was_left_ends()  # the lock is gone, so nothing would hold the write up now

    assert caplog.messages == [given_up(person)]
    assert counted_for(migrated_database_url, person) == {("scoring", MODEL): of_calls(1)}


@pytest.mark.parametrize("cancelled", [False, True], ids=["left alone", "cancelled meanwhile"])
async def test_a_silent_database_holds_the_caller_up_for_the_limit_and_no_longer(
    migrated_database_url: str,
    person: int,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    cancelled: bool,
) -> None:
    monkeypatch.setattr(counting, "WRITE_SECONDS", 1.0)
    async with database_that_can_fall_silent(migrated_database_url) as database:
        engine = make_engine(database.url)
        sessions = make_sessionmaker(engine)
        await ask(sessions, person)  # so the next count takes a connection that has answered
        database.fall_silent()
        started = time.monotonic()
        asking = asyncio.create_task(ask(sessions, person))
        if cancelled:
            await asyncio.sleep(0.9)
            asking.cancel()
        [end] = await asyncio.gather(asking, return_exceptions=True)
        waited = time.monotonic() - started
    await what_was_left_ends()
    await engine.dispose()

    assert waited < 1.7  # a cancelled caller waits out what is left of the limit, not a new one
    assert isinstance(end, asyncio.CancelledError) if cancelled else end == SAID
    # The driver says for itself that it gave the connection up.
    assert [
        record.getMessage() for record in caplog.records if record.name.split(".")[0] != "psycopg"
    ] == [given_up(person)]
    assert counted_for(migrated_database_url, person) == {("scoring", MODEL): of_calls(1)}


async def test_a_person_deleted_while_the_model_answers_is_neither_counted_nor_warned_of(
    migrated_database_url: str,
    sessions: Sessions,
    person: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with counted(sessions, person, "scoring", PROVIDER):
        await scripted(AIMessage(SAID, usage_metadata=METADATA)).ainvoke("Rate this.")
        delete(migrated_database_url, person)

    assert caplog.messages == []
    assert counted_for(migrated_database_url, person) == {}


async def test_a_caller_cancelled_as_the_count_is_written_is_cancelled_once_it_is(
    migrated_database_url: str, sessions: Sessions, person: int
) -> None:
    await ask(sessions, person)
    with another_connection(migrated_database_url) as holder:
        holder.execute(text("SELECT 1 FROM model_usage FOR UPDATE"))
        asking = asyncio.create_task(ask(sessions, person))
        await until_waiting(migrated_database_url, 1)
        asking.cancel()
        await asyncio.sleep(0)  # the cancellation reaches it while the count still waits
        holder.rollback()
        with pytest.raises(asyncio.CancelledError):
            await asking
    await what_was_left_ends()

    assert counted_for(migrated_database_url, person) == {("scoring", MODEL): of_calls(2)}


# Who counts

# Every module that sends a model anything, with the one that counts what came of it.
COUNTED_BY = {
    "briefs/runs.py": "briefs/runs.py",
    "interview/graph.py": "interview/graph.py",
    "interview/runs.py": "interview/graph.py",  # runs that graph
    "questions/runs.py": "questions/runs.py",
    "scoring/graph.py": "scoring/batch.py",  # one rating, for the batch that asked for it
    "tailoring/runs.py": "tailoring/runs.py",
}
# The usual ways of asking one, each with something to ask it: a call that passes
# nothing is something else, such as reading an upload's stream.
ASKS = re.compile(r"\.(a?invoke|a?batch\w*|a?stream\w*|a?generate\w*|messages\.[\w.]+)\((?!\))")


@pytest.mark.parametrize(
    "asking",
    [
        "model.ainvoke(prompt)",
        "model.abatch_as_completed(prompts)",
        "model.stream(prompt)",
        "model.astream_events(prompt)",
        "model.agenerate([prompt])",
        "model.generate_prompt([prompt])",
        "client.messages.create(**request)",
        "client.beta.messages.batches.create(requests=requests)",
    ],
)
def test_the_usual_ways_of_asking_a_model_are_noticed(asking: str) -> None:
    assert ASKS.search(asking)


def test_every_request_to_a_model_on_a_persons_key_is_counted() -> None:
    sources = {
        path.relative_to(SOURCE).as_posix(): path.read_text() for path in SOURCE.rglob("*.py")
    }
    # The evaluation runs on its operator's own key and people it makes up.
    service = {name: text for name, text in sources.items() if not name.startswith("evaluation/")}

    assert {name for name, text in service.items() if ASKS.search(text)} == set(COUNTED_BY), (
        "A new request to a model on a person's key goes inside job_board.usage.counting.counted, "
        "and is named here with the module that wraps it"
    )
    for counting_module in COUNTED_BY.values():
        assert "async with counted(" in service[counting_module], counting_module
    assert [name for name, text in service.items() if "scoring.graph import" in text] == [
        "scoring/batch.py"
    ]
