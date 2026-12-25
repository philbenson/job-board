"""The database engine, and its sessions, one per request.

The service's engine and its session maker live on the application's state,
made and disposed of by the lifespan in ``app.py``.

Invariant: the text of a statement that fails holds no value, neither one it
was given nor one of the row it met. An error nothing catches is written to
the log, and the values may be a person's resume, what they look for, or what
they ask to be paid.

The pool of the interview's steps, in ``interview/saver.py``, is the driver's
own, and so are its errors: whoever logs one gives no more than its type.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from psycopg import Error
from sqlalchemy import URL, event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# How long a connection waits on a host that has gone without closing it. Such a
# host only never answers, and Linux by itself goes on asking for some 15 minutes.
# 15 seconds of that, and 10 to connect anew, end before a request that waits for
# a place in the pool is refused, at SQLAlchemy's 30.
#
# A statement may still run for as long as it needs: a living host's system
# acknowledges what it was sent while its database works. So a database that
# hangs on a host that still acknowledges is not noticed here.
CONNECTION_LIMITS = {
    "connect_timeout": 10,  # seconds, as are the next two
    "keepalives_idle": 30,
    "keepalives_interval": 5,
    "keepalives_count": 3,
    # Milliseconds, for what was sent and never acknowledged, such as the pool's
    # question whether an idle connection still answers. Only Linux keeps it.
    "tcp_user_timeout": 15_000,
}


def _say_nothing_of_the_row(context: ExceptionContext) -> None:
    """Puts what a refusal is and where it happened in the place of the server's words.

    Those quote the values themselves: the row a check refuses, the key that is
    there already, the text that is no number. The errors are changed as they
    are, since a new one would be raised from the driver's, which a traceback
    prints too. Their class, their SQLSTATE and ``diag`` stay for whoever asks.
    """
    error = context.original_exception
    if not isinstance(error, Error) or error.sqlstate is None:
        return  # no answer of the server's: a connection that failed, say
    places = {
        "table": error.diag.table_name,
        "column": error.diag.column_name,
        "constraint": error.diag.constraint_name,
    }
    said = ", ".join(
        [f"SQLSTATE {error.sqlstate}", *(f"{of} {name}" for of, name in places.items() if name)]
    )
    if (raised := context.sqlalchemy_exception) is not None:
        raised.args = tuple(str(part).replace(str(error), said) for part in raised.args)
    error.args = (said,)


def make_engine(address: str | URL) -> AsyncEngine:
    """The engine for a database that holds what people say of themselves."""
    engine = create_async_engine(
        address, pool_pre_ping=True, hide_parameters=True, connect_args=CONNECTION_LIMITS
    )
    event.listen(engine.sync_engine, "handle_error", _say_nothing_of_the_row)
    return engine


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # Rows read before a commit stay readable after it, without another query.
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session for one request, closed when the request ends.

    Nothing is committed here: what writes commits its own work, so a request
    that only reads writes nothing. It may still lock a row, as the read of how
    a lead stands does, and the lock goes with the session.
    """
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session
