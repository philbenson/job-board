"""That the tests which make two sessions meet wait for the one they mean."""

import asyncio

import pytest
from sqlalchemy import Connection, text
from waiting_sessions import another_connection, until_waiting

OF_THE_HOLDER, OF_ANOTHER = 730_001, 730_002


def take(connection: Connection, lock: int) -> None:
    connection.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": lock})


async def test_a_session_that_waits_for_another_ones_lock_is_not_the_one_waited_for(
    migrated_database_url: str,
) -> None:
    url = migrated_database_url
    with (
        # The two that wait end last, or their end would wait for a lock still held.
        another_connection(url) as waits_for_another,
        another_connection(url) as waits_for_the_holder,
        another_connection(url) as another,
        another_connection(url) as holder,
    ):
        take(holder, OF_THE_HOLDER)
        take(another, OF_ANOTHER)
        elsewhere = asyncio.create_task(asyncio.to_thread(take, waits_for_another, OF_ANOTHER))
        await until_waiting(url, another)

        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.3):
                await until_waiting(url, holder)

        here = asyncio.create_task(asyncio.to_thread(take, waits_for_the_holder, OF_THE_HOLDER))
        await until_waiting(url, holder)
        assert not here.done()

        another.rollback()
        holder.rollback()
        await asyncio.gather(elsewhere, here)
