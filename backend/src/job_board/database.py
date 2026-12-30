"""The database engine, and what makes its sessions.

Invariant: the text of a statement that fails holds no value, neither one it
was given nor one of the row it met. An error nothing catches is written to
the log, and the values may be a person's resume, what they look for, or what
they ask to be paid.

It does not hold for the pool of ``interview/saver.py``, which is the driver's own:
whoever logs an error of that one gives no more than its type.
"""

from psycopg import Error
from sqlalchemy import URL, event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# How long a connection waits on a host that has gone without closing it, where Linux
# by itself goes on asking for some 15 minutes.
#
# ``tcp_user_timeout`` and ``connect_timeout`` stay under 30 seconds together: that is when
# SQLAlchemy refuses a request that waits for a place in the pool. The keepalives are for a
# connection that has nothing on its way and waits for an answer. They take up to 45, 30
# and then 5 three times, so a request that waits meanwhile may be refused.
#
# A statement may still run for as long as it needs, since a living host acknowledges
# what it was sent while its database works. A database that hangs on such a host is
# not noticed here.
CONNECTION_LIMITS = {
    "connect_timeout": 10,  # seconds, as are the next two
    "keepalives_idle": 30,
    "keepalives_interval": 5,
    "keepalives_count": 3,
    # Milliseconds, for what was sent and never acknowledged. Only Linux keeps it.
    "tcp_user_timeout": 15_000,
}


def _hide_row_values(context: ExceptionContext) -> None:
    """Puts what a refusal is and where it happened in the place of the server's words.

    Those quote the values: the row a check refuses, the key that is there already.
    The errors are changed as they are, since a new one would be raised from the
    driver's, which a traceback prints too. ``diag`` stays as it was, values and all: read
    names from it, and never log it.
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
    engine = create_async_engine(
        address, pool_pre_ping=True, hide_parameters=True, connect_args=CONNECTION_LIMITS
    )
    event.listen(engine.sync_engine, "handle_error", _hide_row_values)
    return engine


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
