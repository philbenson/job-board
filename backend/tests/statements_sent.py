"""What a piece of code asks of the database, for a test that counts it.

A count is the same on a busy machine and on a quiet one, which a time is not.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine


class Sent(NamedTuple):
    statement: str
    parameters: Any


@contextmanager
def statements_sent(holding: str = "") -> Iterator[list[Sent]]:
    """Every statement with ``holding`` in it that any engine of this process sends meanwhile."""
    sent: list[Sent] = []

    def keep(
        _connection: object, _cursor: object, statement: str, parameters: Any, *_rest: object
    ) -> None:
        if holding in statement:
            sent.append(Sent(statement, parameters))

    event.listen(Engine, "before_cursor_execute", keep)
    try:
        yield sent
    finally:
        event.remove(Engine, "before_cursor_execute", keep)


async def pages_read(engine: AsyncEngine, sent: Sent) -> int:
    """The pages of 8 kB that PostgreSQL goes through to answer a statement, asked again now.

    One that is read twice is counted twice, and it makes no difference whether
    it was in memory already.
    """
    async with engine.connect() as connection:
        [[plan]] = await connection.exec_driver_sql(
            f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sent.statement}", sent.parameters
        )
    whole = plan[0]["Plan"]
    pages: int = whole["Shared Hit Blocks"] + whole["Shared Read Blocks"]
    return pages
