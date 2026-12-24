"""Two requests made to meet in the database: one holds a lock, and the other is seen to wait."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

from resume_service import run
from sqlalchemy import Connection, create_engine


@contextmanager
def another_connection(database_url: str) -> Iterator[Connection]:
    """A connection whose open transaction holds the service's up until the test ends it."""
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            yield connection
            connection.rollback()
    finally:
        engine.dispose()


async def until_waiting(database_url: str, sessions: int) -> None:
    """Return once this many of the database's sessions wait for a lock."""
    async with asyncio.timeout(10):
        while True:
            (row,) = run(
                database_url,
                "SELECT count(*) AS waiting FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'",
            )
            if row.waiting >= sessions:
                return
            await asyncio.sleep(0.02)
