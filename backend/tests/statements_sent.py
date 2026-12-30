"""What a piece of code asks of the database, for a test that counts it.

A count is the same on a busy machine and on a quiet one, which a time is not.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

from sqlalchemy import event
from sqlalchemy.engine import Engine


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
