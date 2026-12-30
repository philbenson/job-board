"""What a batch writes to the log, and that the key is never in it."""

import logging
from collections.abc import Iterator
from contextlib import nullcontext

import pytest
from canned_anthropic import canned_anthropic, error, message, rating
from planted_batches import SERVICE_KEY, add_person, add_posting, new_key
from planted_batches import engine as engine
from scripted_ratings import GOOD, UNREADABLE, Fake, real, run, status_error
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from job_board.database import make_sessionmaker
from job_board.scoring.batch import BatchResult, score_everyone, score_person
from job_board.scoring.model import RatingModel


@pytest.fixture
def every_logger_at_debug(caplog: pytest.LogCaptureFixture) -> Iterator[pytest.LogCaptureFixture]:
    caplog.set_level(logging.DEBUG)
    for name in list(logging.root.manager.loggerDict):
        caplog.set_level(logging.DEBUG, logger=name)
    yield caplog


async def test_writes_one_line_per_person_naming_the_end(
    engine: AsyncEngine, every_logger_at_debug: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    for _ in range(3):
        await add_posting(engine)
    await run(engine, person, Fake(GOOD, UNREADABLE, status_error(429)))
    ours = [
        record.getMessage()
        for record in every_logger_at_debug.records
        if record.name.startswith("job_board.scoring")
    ]
    assert ours == [f"person {person}: 1 rated, 1 unreadable, stopped: rate-limited"]


async def test_never_logs_or_raises_the_key(
    engine: AsyncEngine,
    every_logger_at_debug: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    closed_port: int,
) -> None:
    key = new_key()
    people = [await add_person(engine, key=key) for _ in range(3)]
    for _ in range(2):
        await add_posting(engine)
    sessionmaker = make_sessionmaker(engine)
    replies = [
        rating(4, "A close match."),
        message(f'{{"score": 9, "reason": "{key}"}}'),  # a reply quoting the key is dropped
        error(401, "authentication_error"),
    ]
    results: list[BatchResult] = []
    with canned_anthropic(*replies) as server:
        results.append(
            await score_person(
                engine,
                sessionmaker,
                people[0],
                service_key=SERVICE_KEY,
                model_factory=real(server.url),
            )
        )
        results.append(
            await score_person(
                engine,
                sessionmaker,
                people[1],
                service_key=SERVICE_KEY,
                model_factory=real(server.url),
            )
        )
    results.append(
        await score_person(
            engine,
            sessionmaker,
            people[2],
            service_key=SERVICE_KEY,
            model_factory=real(f"http://127.0.0.1:{closed_port}"),
        )
    )

    def boom(given: str) -> nullcontext[RatingModel]:
        raise RuntimeError(f"a failure quoting {given}")

    results.extend(
        await score_everyone(engine, sessionmaker, service_key=SERVICE_KEY, model_factory=boom)
    )

    assert any(result.end == "stopped" for result in results)  # the failing paths ran
    shown = [
        every_logger_at_debug.text,
        *(repr(record.args) for record in every_logger_at_debug.records),
        *(record.exc_text or "" for record in every_logger_at_debug.records),
        *(repr(result) for result in results),
        *capsys.readouterr(),
    ]
    assert not [text_ for text_ in shown if key in text_]
    assert not [text_ for text_ in shown if key[-12:] in text_]


async def test_stops_a_batch_that_fails_in_an_unforeseen_way_naming_only_the_kind(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    person = await add_person(engine)
    await add_posting(engine)

    def boom(given: str) -> nullcontext[RatingModel]:
        raise RuntimeError(f"a failure quoting {given}")

    [result] = await score_everyone(
        engine, make_sessionmaker(engine), service_key=SERVICE_KEY, model_factory=boom
    )
    assert result == BatchResult(
        person, rated=0, unreadable=0, end="stopped", reason="unexpected: RuntimeError"
    )
    assert f"person {person}: 0 rated, 0 unreadable, stopped: unexpected: RuntimeError" in (
        caplog.messages
    )


async def test_a_connection_the_database_refuses_stops_that_person_alone(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    people = [await add_person(engine) for _ in range(3)]
    await add_posting(engine)
    connect, asked = AsyncEngine.connect, iter(range(3))

    def second_refused(self: AsyncEngine) -> AsyncConnection:
        if next(asked) == 1:
            raise OperationalError("too many connections", None, Exception())
        return connect(self)

    monkeypatch.setattr(AsyncEngine, "connect", second_refused)
    results = await score_everyone(
        engine, make_sessionmaker(engine), service_key=SERVICE_KEY, model_factory=Fake(GOOD)
    )
    assert results == [
        BatchResult(people[0], 1, 0, "finished"),
        BatchResult(people[1], 0, 0, "stopped", "unexpected: OperationalError"),
        BatchResult(people[2], 1, 0, "finished"),
    ]
