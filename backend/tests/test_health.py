import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI
from settings_for_tests import make_settings
from silent_database import database_that_can_fall_silent
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.app import create_app
from job_board.logging_setup import LOGGER_NAME
from job_board.web import health

OK = {"status": "ok", "database": "ok"}
UNAVAILABLE = {"status": "unavailable", "database": "unreachable"}


def unreachable_url(port: int) -> str:
    return f"postgresql://job_board:s3cret@127.0.0.1:{port}/job_board"


@asynccontextmanager
async def serving(database_url: str) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(make_settings(database_url=database_url))
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield app, client


async def get_health(database_url: str) -> httpx.Response:
    async with serving(database_url) as (_app, client):
        return await client.get("/health")


class HeldDatabase:
    """Stands in for the engine. Each question waits to be let through, and is counted."""

    def __init__(self) -> None:
        self.asked = 0
        self.failure: Exception | None = None
        self.answers = asyncio.Event()
        self.takes_connections_back = asyncio.Event()
        self.takes_connections_back.set()

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[HeldDatabase]:
        self.asked += 1
        yield self
        await self.takes_connections_back.wait()

    async def execute(self, _statement: object) -> None:
        await self.answers.wait()
        if self.failure is not None:
            raise self.failure


class CountingProbe(health.DatabaseProbe):
    """Counts the requests that wait for the database's answer.

    A request passes through worker threads on its way there, so no number of turns of the
    event loop says that it has arrived.
    """

    def __init__(self) -> None:
        super().__init__()
        self.waiting = 0

    async def failure(self, engine: AsyncEngine) -> Exception | None:
        self.waiting += 1
        try:
            return await super().failure(engine)
        finally:
            self.waiting -= 1


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while True:
            if condition():
                return
            await asyncio.sleep(0.005)


async def test_ok_when_the_database_answers(database_url: str) -> None:
    response = await get_health(database_url)
    assert response.status_code == 200
    assert response.json() == OK


async def test_unavailable_quickly_when_the_server_is_down(closed_port: int) -> None:
    started = time.monotonic()
    response = await get_health(unreachable_url(closed_port))
    assert time.monotonic() - started < health.HEALTH_CHECK_TIMEOUT_SECONDS
    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


async def test_unavailable_within_the_ceiling_when_the_server_hangs(
    silent_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health, "HEALTH_CHECK_TIMEOUT_SECONDS", 0.3)
    started = time.monotonic()
    # Without a working ceiling, psycopg would wait minutes; fail in seconds instead.
    response = await asyncio.wait_for(get_health(unreachable_url(silent_port)), 5)
    assert time.monotonic() - started < 1.5
    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


async def test_unavailable_within_the_ceiling_when_a_database_that_answered_falls_silent(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with database_that_can_fall_silent(database_url) as database:
        # As the service's own setting names it, without the driver.
        address = database.url.set(drivername="postgresql").render_as_string(hide_password=False)
        async with serving(address) as (app, client):
            assert (await client.get("/health")).json() == OK
            monkeypatch.setattr(health, "HEALTH_CHECK_TIMEOUT_SECONDS", 0.3)
            database.fall_silent()
            started = time.monotonic()
            response = await client.get("/health")
            waited = time.monotonic() - started
            database.hang_up()  # or the end of the service would wait for the driver to give up

    assert waited < 1.3  # the driver takes ten seconds more to let go of what it asked
    assert response.status_code == 503
    assert response.json() == UNAVAILABLE
    assert app.state.database_probe.asking == set()


async def test_a_failure_leaks_nothing_about_why(
    closed_port: int, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Building the service would set its own loggers to info, dropping their debug lines unread.
    monkeypatch.setattr("job_board.app.configure_logging", lambda: None)
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        response = await get_health(unreachable_url(closed_port))
    for leak in ("127.0.0.1", str(closed_port), "s3cret", "postgresql", "refused", "Error"):
        assert leak not in response.text
    assert [
        record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING
    ] == ["database health check failed: OperationalError"]
    for leak in ("127.0.0.1", str(closed_port), "s3cret", "postgresql"):
        assert leak not in caplog.text


async def test_many_requests_at_once_take_one_connection(database_url: str) -> None:
    async with database_that_can_fall_silent(database_url) as database:
        address = database.url.set(drivername="postgresql").render_as_string(hide_password=False)
        async with serving(address) as (app, client):
            probe = app.state.database_probe = CountingProbe()
            pool = app.state.engine.pool
            database.fall_silent()
            asking = [asyncio.create_task(client.get("/health")) for _ in range(50)]
            await until(lambda: probe.waiting == 50 and pool.checkedout() > 0)
            taken = pool.checkedout()
            database.hang_up()
            responses = await asyncio.gather(*asking)

    assert taken == 1
    assert [response.status_code for response in responses] == [503] * 50


async def test_a_request_that_gives_up_leaves_the_others_their_answer() -> None:
    database = HeldDatabase()
    async with serving(unreachable_url(1)) as (app, client):
        app.state.engine = database
        probe = app.state.database_probe = CountingProbe()
        first = asyncio.create_task(client.get("/health"))  # puts the question to the database
        await until(lambda: database.asked == 1)
        others = [asyncio.create_task(client.get("/health")) for _ in range(2)]
        await until(lambda: probe.waiting == 3)
        first.cancel()
        await until(first.done)
        still_waiting = probe.waiting
        database.answers.set()
        answers = await asyncio.gather(*others)

    assert first.cancelled()
    assert still_waiting == 2
    assert [answer.json() for answer in answers] == [OK, OK]
    assert database.asked == 1


async def test_a_failure_is_told_to_everybody_who_waited_and_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    database = HeldDatabase()
    database.failure = OSError("no way to 127.0.0.1")
    async with serving(unreachable_url(1)) as (app, client):
        app.state.engine = database
        probe = app.state.database_probe = CountingProbe()
        asking = [asyncio.create_task(client.get("/health")) for _ in range(3)]
        await until(lambda: probe.waiting == 3)
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            database.answers.set()
            responses = await asyncio.gather(*asking)

    assert [response.status_code for response in responses] == [503] * 3
    assert [response.json() for response in responses] == [UNAVAILABLE] * 3
    assert [record.getMessage() for record in caplog.records] == [
        "database health check failed: OSError"
    ]


async def test_a_request_made_after_the_database_answered_asks_again() -> None:
    database = HeldDatabase()
    database.takes_connections_back.clear()
    database.answers.set()
    async with serving(unreachable_url(1)) as (app, client):
        app.state.engine = database
        first = await asyncio.wait_for(client.get("/health"), 1)
        # The first question is answered, and its connection is still on its way back.
        database.failure = OSError()
        second = await client.get("/health")
        database.takes_connections_back.set()

    assert (first.status_code, second.status_code) == (200, 503)
    assert database.asked == 2
