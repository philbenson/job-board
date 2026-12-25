from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

import job_board
from job_board.database import make_engine
from job_board.interview.saver import saver_pool

SOURCE = Path(job_board.__file__).parent
# As the driver says them back. Only Linux keeps the last, so what they do to a
# host that is gone is not tested here.
GIVES_UP = {
    "connect_timeout": "10",
    "keepalives_idle": "30",
    "keepalives_interval": "5",
    "keepalives_count": "3",
    "tcp_user_timeout": "15000",
}


async def test_a_failed_statements_text_holds_none_of_its_values(module_database_url: str) -> None:
    engine = make_engine(module_database_url)
    try:
        async with engine.connect() as connection:
            with pytest.raises(DBAPIError) as failure:
                await connection.execute(text("SELECT 1 / 0, :place"), {"place": "Zanzibar"})
    finally:
        await engine.dispose()

    assert "SELECT 1 / 0" in str(failure.value)
    assert "Zanzibar" not in str(failure.value)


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


def test_no_other_engine_is_made_where_people_are_real() -> None:
    makers = {
        str(module.relative_to(SOURCE))
        for module in SOURCE.rglob("*.py")
        if "create_async_engine(" in module.read_text()
    }

    # The evaluation's people are made up, in a database of its own.
    assert makers == {"database.py", "evaluation/interview.py"}
