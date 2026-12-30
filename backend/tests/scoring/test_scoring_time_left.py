"""A batch in the time a function has: it starts a rating only while there is time to keep it."""

import logging
from datetime import timedelta

import anthropic
import pytest
from planted_batches import SERVICE_KEY, START, add_person, add_posting, add_postings, scores_of
from planted_batches import engine as engine
from scripted_ratings import GOOD, Fake, connection_error, run
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.database import make_sessionmaker
from job_board.logging_setup import LOGGER_NAME
from job_board.providers.anthropic import ANTHROPIC
from job_board.scoring.batch import BatchResult, End, score_person, time_for_one_rating

ENOUGH = time_for_one_rating(ANTHROPIC)


class Remaining:
    """What ``time_left`` answers, one value per question, the last one again and again."""

    def __init__(self, *seconds: float) -> None:
        self.seconds = list(seconds)

    def __call__(self) -> float:
        return self.seconds.pop(0) if len(self.seconds) > 1 else self.seconds[0]


async def test_stops_between_two_ratings_when_time_runs_short_and_the_next_run_goes_on(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    person = await add_person(engine)
    oldest, middle, newest = [
        await add_posting(engine, published=START + timedelta(days=day)) for day in range(3)
    ]
    fake = Fake(GOOD)
    first = await score_person(
        engine,
        make_sessionmaker(engine),
        person,
        service_key=SERVICE_KEY,
        model_factory=fake,
        time_left=Remaining(ENOUGH, ENOUGH - 0.001),
    )
    assert first == BatchResult(person, rated=1, unreadable=0, end="out of time")
    assert not first.failed
    assert fake.calls == 1  # the second request was never sent, so never paid for
    assert await scores_of(engine, person) == [(newest, "scored", 4)]
    assert caplog.messages[-1] == f"person {person}: 1 rated, 0 unreadable, out of time"
    assert caplog.records[-1].levelno == logging.INFO

    second = await run(engine, person, fake)  # the lock was let go, and no limit is given
    assert second == BatchResult(person, rated=2, unreadable=0, end="finished")
    assert [posting for posting, _, _ in await scores_of(engine, person)] == [
        newest,
        middle,
        oldest,
    ]


@pytest.mark.parametrize(
    ("answered", "end", "reason"),
    [(0, "stopped", "timed-out"), (1, "out of time", None)],
    ids=["no answer since", "answered since"],
)
async def test_running_short_of_time_hides_no_request_that_got_no_answer(
    engine: AsyncEngine, answered: int, end: End, reason: str | None
) -> None:
    person = await add_person(engine)
    await add_postings(engine, 3)
    result = await score_person(
        engine,
        make_sessionmaker(engine),
        person,
        service_key=SERVICE_KEY,
        model_factory=Fake(connection_error(anthropic.APITimeoutError), GOOD),
        time_left=Remaining(*[ENOUGH] * (1 + answered), ENOUGH - 0.001),
    )
    assert result == BatchResult(person, rated=answered, unreadable=0, end=end, reason=reason)


async def test_a_batch_out_of_time_before_its_first_rating_still_reports_what_was_left_out(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    interns = [await add_posting(engine, title="Software Engineer Intern") for _ in range(3)]
    await add_posting(engine, title="Office Coordinator")  # outside the person's search
    await add_posting(engine)
    fake = Fake(GOOD)
    result = await score_person(
        engine,
        make_sessionmaker(engine),
        person,
        service_key=SERVICE_KEY,
        model_factory=fake,
        time_left=Remaining(ENOUGH - 0.001),
    )
    assert result == BatchResult(
        person, rated=0, unreadable=0, end="out of time", outside_by_title=1
    )
    assert fake.calls == 0
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT person_id, posting_id, kind, word FROM dropped_postings ORDER BY 2")
        )
        assert [tuple(row) for row in rows] == [
            (person, intern, "level", "intern") for intern in interns
        ]


async def test_a_batch_with_every_posting_rated_is_finished_however_little_time_is_left(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    result = await score_person(
        engine,
        make_sessionmaker(engine),
        person,
        service_key=SERVICE_KEY,
        model_factory=Fake(GOOD),
        time_left=Remaining(ENOUGH, 0),
    )
    assert result == BatchResult(person, rated=1, unreadable=0, end="finished")
