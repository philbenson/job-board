import asyncio
import traceback
from pathlib import Path

import pytest
from psycopg_pool.base import AttemptWithBackoff
from silent_database import database_that_can_fall_silent
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from job_board.database import make_engine
from job_board.interview.saver import saver_pool

BACKEND = Path(__file__).resolve().parents[1]
SOURCE = BACKEND / "src" / "job_board"
MIGRATIONS = BACKEND / "migrations"
WORD = "Zanzibar"  # what a person wrote; named, since a traceback quotes the lines of the test
# As the driver says them back. Only Linux keeps the last, so what they do to a
# host that is gone is not tested here.
GIVES_UP = {
    "connect_timeout": "10",
    "keepalives_idle": "30",
    "keepalives_interval": "5",
    "keepalives_count": "3",
    "tcp_user_timeout": "15000",
}


@pytest.mark.parametrize(
    ("statement", "said"),
    [
        pytest.param("SELECT 1 / 0, :word", "SQLSTATE 22012", id="a parameter"),
        pytest.param(
            "INSERT INTO resumes (person_id, object_key, size_bytes, text_state, text) "
            "SELECT id, 'key', 1, 'no-such-state', :word FROM people",
            "SQLSTATE 23514, table resumes, constraint ck_resumes_text_state",
            id="a broken check",
        ),
        pytest.param(
            "INSERT INTO resumes (person_id, object_key) SELECT id, :word FROM people",
            "SQLSTATE 23502, table resumes, column size_bytes",
            id="a missing value",
        ),
        pytest.param(
            "INSERT INTO people (clerk_user_id) VALUES (:word)",
            "SQLSTATE 23505, table people, constraint uq_people_clerk_user_id",
            id="a duplicate key",
        ),
        pytest.param("SELECT CAST(:word AS integer)", "SQLSTATE 22P02", id="a failed cast"),
    ],
)
async def test_a_statement_that_fails_says_where_and_none_of_its_values(
    module_database_url: str, statement: str, said: str
) -> None:
    engine = make_engine(module_database_url)
    try:
        async with engine.connect() as connection:  # what it writes is never committed
            await connection.execute(
                text("INSERT INTO people (clerk_user_id) VALUES (:word)"), {"word": WORD}
            )
            with pytest.raises(DBAPIError) as failure:
                await connection.execute(text(statement), {"word": WORD})
    finally:
        await engine.dispose()

    # As the log has it, with the driver's own error, which the other was raised from.
    logged = "".join(traceback.format_exception(failure.value))
    assert WORD not in logged
    assert f"{type(failure.value.orig).__name__}) {said}\n[SQL: " in logged


async def test_each_pools_connection_gives_up_on_a_host_that_is_gone(database_url: str) -> None:
    engine = make_engine(database_url)
    try:
        async with engine.connect() as connection:
            in_the_engine = (await connection.get_raw_connection()).driver_connection
            assert in_the_engine is not None
            limits = in_the_engine.info.get_parameters()
    finally:
        await engine.dispose()
    async with saver_pool(database_url) as pool, pool.connection() as in_the_saver:
        limits_of_the_saver = in_the_saver.info.get_parameters()

    for given in (limits, limits_of_the_saver):
        assert {name: given.get(name) for name in GIVES_UP} == GIVES_UP


async def test_who_waits_for_the_interviews_steps_is_served_when_the_database_is_back(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ten times as fast as in the service, where this is eight seconds without a database.
    monkeypatch.setattr(AttemptWithBackoff, "INITIAL_DELAY", AttemptWithBackoff.INITIAL_DELAY / 10)
    async with database_that_can_fall_silent(database_url) as relay:
        pool = saver_pool(relay.url.render_as_string(hide_password=False))
        pool.timeout /= 10
        pool.reconnect_timeout /= 10
        relay.turn_away()
        asyncio.get_running_loop().call_later(0.8, relay.let_in)

        async with pool, pool.connection() as connection:
            assert await (await connection.execute("SELECT 1 AS one")).fetchone() == {"one": 1}


def test_no_other_engine_is_made_where_people_are_real() -> None:
    makers = {
        str(module.relative_to(BACKEND))
        for folder in (SOURCE, MIGRATIONS)
        for module in folder.rglob("*.py")
        if "create_async_engine(" in module.read_text()
    }

    # The evaluation's people are made up, in a database of its own.
    assert makers == {"src/job_board/database.py", "src/job_board/evaluation/interview.py"}
