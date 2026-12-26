"""Two sessions made to meet in the database: one holds a lock that the other waits for."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from resume_service import run
from sqlalchemy import Connection, create_engine
from sqlalchemy.ext.asyncio import AsyncConnection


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


async def until_waiting(database_url: str, holder: Connection | AsyncConnection) -> None:
    """Return once a session waits for a lock that this connection holds, and for no other's."""
    held = holder.sync_connection if isinstance(holder, AsyncConnection) else holder
    assert held is not None, "the holder has not been opened"
    driver: Any = held.connection.driver_connection
    number: int = driver.info.backend_pid  # known since it connected, so nothing is sent
    waiting = "SELECT pid FROM pg_stat_activity WHERE :holder = ANY (pg_blocking_pids(pid))"
    async with asyncio.timeout(10):
        while True:
            if run(database_url, waiting, holder=number):
                return
            await asyncio.sleep(0.02)
