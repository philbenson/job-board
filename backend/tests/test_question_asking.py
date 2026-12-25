"""What may be asked, when, and what is kept of a question once the next one is asked."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from planted_leads import Planted, Reader
from planted_questions import KEY, SERVICE_KEY, asked_before, question_rows, save_key
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.database import make_engine, make_sessionmaker
from job_board.model_key.sealing import open_sealed
from job_board.on_request.taking import NoneLeft, NoSuchLead, NoWorkingKey, StillRunning
from job_board.providers.anthropic import ANTHROPIC
from job_board.questions.answer import TextPart
from job_board.questions.asking import (
    Asked,
    Questions,
    end_question,
    questions_of,
    take_question,
)
from job_board.questions.limits import QUESTIONS_A_DAY, STALE_AFTER

type Sessions = async_sessionmaker[AsyncSession]

QUESTION = "Which of these pay over $70,000?"
STALE = STALE_AFTER.total_seconds() + 1
A_DAY = timedelta(hours=24).total_seconds()


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@pytest.fixture
def reader(planted: Planted) -> Reader:
    """A person with a working key."""
    reader = planted.person()
    save_key(planted, reader)
    return reader


@pytest.fixture
async def sessions(migrated_database_url: str) -> AsyncIterator[Sessions]:
    engine = make_engine(migrated_database_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def take(
    sessions: Sessions, reader: Reader, question: str = QUESTION, about: int | None = None
) -> Asked:
    async with sessions() as session:
        return await take_question(session, reader.id, question, about)


async def shown(sessions: Sessions, reader: Reader) -> Questions:
    async with sessions() as session:
        return await questions_of(session, reader.id)


async def test_a_question_taken_reads_as_running_and_as_one_fewer_left(
    sessions: Sessions, reader: Reader
) -> None:
    before = await shown(sessions, reader)
    assert (before.last, before.left, before.a_day) == (None, QUESTIONS_A_DAY, QUESTIONS_A_DAY)

    asked = await take(sessions, reader)

    assert asked.key.provider is ANTHROPIC
    assert open_sealed(asked.key.sealed, reader.id, "anthropic", service_key=SERVICE_KEY) == KEY
    now = await shown(sessions, reader)
    assert now.last is not None
    assert (now.last.question, now.last.running) == (QUESTION, True)
    assert (now.last.answer, now.last.failure, now.last.about) == (None, None, None)
    assert (now.left, now.next_at) == (QUESTIONS_A_DAY - 1, None)


async def test_a_question_ends_once_and_what_ended_it_first_stays(
    sessions: Sessions, reader: Reader
) -> None:
    asked = await take(sessions, reader)

    assert await end_question(sessions, asked.id, answer=[TextPart(text="Two of them.")])
    assert not await end_question(sessions, asked.id, failure="interrupted")

    last = (await shown(sessions, reader)).last
    assert last is not None
    assert (last.running, last.failure) == (False, None)
    assert last.answer == [TextPart(text="Two of them.")]


async def test_an_answer_kept_by_an_earlier_version_is_still_read(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    """Written out whole, so that a new field with no default, which it lacks, fails here."""
    kept: list[dict[str, Any]] = [
        {"text": "Look at "},
        {
            "lead": {
                "posting_id": 12,
                "title": "Engineer",
                "company": "Example Co",
                "url": "https://boards.example.com/jobs/12",
                "source": "greenhouse",
            }
        },
    ]
    asked_before(planted, reader, seconds_ago=1, answer=kept)

    last = (await shown(sessions, reader)).last

    assert last is not None and last.answer is not None
    assert [part.model_dump() for part in last.answer] == kept


@pytest.mark.parametrize("refused", [False, True])
async def test_without_a_working_key_nothing_is_written(
    planted: Planted, sessions: Sessions, refused: bool
) -> None:
    keyless = planted.person()
    if refused:
        save_key(planted, keyless, failure="rejected")
    with pytest.raises(NoWorkingKey):
        await take(sessions, keyless)
    assert question_rows(planted, keyless) == []


async def test_a_question_is_about_a_job_rated_for_its_person_and_no_other(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    unrated, theirs = planted.posting(title="Unrated"), planted.posting(title="Theirs")
    planted.score(planted.person(), theirs)
    for posting in (unrated, theirs, 2**62):
        with pytest.raises(NoSuchLead):
            await take(sessions, reader, about=posting)
    assert question_rows(planted, reader) == []

    closed = planted.posting(title="Staff Engineer", company="Example Works", closed=True)
    planted.score(reader, closed)
    asked = await take(sessions, reader, about=closed)

    assert asked.about == closed
    last = (await shown(sessions, reader)).last
    assert last is not None
    assert last.about is not None
    assert (last.about.posting_id, last.about.title) == (closed, "Staff Engineer")
    assert last.about.company == "Example Works"


async def test_two_questions_at_once_make_one_run_and_one_refusal(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    results = await asyncio.gather(
        *(take(sessions, reader) for _ in range(2)), return_exceptions=True
    )
    assert sorted(type(result).__name__ for result in results) == ["Asked", "StillRunning"]
    assert len(question_rows(planted, reader)) == 1


async def test_asking_the_next_empties_the_words_of_the_last_and_drops_what_is_a_day_old(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    asked_before(planted, reader, seconds_ago=A_DAY + 60)
    job = planted.posting()
    planted.score(reader, job)
    first = await take(sessions, reader, about=job)
    await end_question(sessions, first.id, answer=[TextPart(text="Yes.")])
    neighbour = planted.person()
    kept = asked_before(planted, neighbour, seconds_ago=A_DAY + 60)

    second = await take(sessions, reader, "And which are remote?")

    rows = [tuple(row) for row in question_rows(planted, reader)]
    assert rows == [
        (first.id, None, None, None, True, None),
        (second.id, "And which are remote?", None, None, False, None),
    ]
    [theirs] = question_rows(planted, neighbour)
    assert (theirs.id, theirs.question) == (kept, "An earlier question")


async def test_a_run_older_than_any_can_be_reads_as_interrupted_and_blocks_no_more(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    alive = planted.person()
    save_key(planted, alive)
    asked_before(planted, alive, seconds_ago=STALE - 60, finished=False)
    with pytest.raises(StillRunning):
        await take(sessions, alive)

    died = asked_before(planted, reader, seconds_ago=STALE, finished=False)
    last = (await shown(sessions, reader)).last
    assert last is not None
    assert (last.running, last.failure) == (False, "interrupted")

    await take(sessions, reader)

    assert not await end_question(sessions, died, answer=[TextPart(text="Too late.")])
    row = question_rows(planted, reader)[0]
    assert (row.id, row.finished, row.failure, row.answer) == (died, True, "interrupted", None)


async def test_the_days_limit_counts_failed_questions_and_says_when_the_next_may_be_asked(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    asked_before(planted, reader, seconds_ago=A_DAY + 60)  # counted no more
    asked_before(planted, reader, seconds_ago=A_DAY - 3600)
    for number in range(QUESTIONS_A_DAY - 2):
        asked_before(planted, reader, seconds_ago=600 - number, failure="declined")
    last_one = await take(sessions, reader)
    await end_question(sessions, last_one.id, failure="declined")

    now = await shown(sessions, reader)
    assert now.left == 0
    assert now.next_at is not None
    wait = now.next_at - datetime.now(UTC)
    assert timedelta(minutes=58) < wait <= timedelta(hours=1)
    with pytest.raises(NoneLeft) as refusal:
        await take(sessions, reader)
    assert refusal.value.next_at == now.next_at
    assert question_rows(planted, reader)[-1].id == last_one.id
