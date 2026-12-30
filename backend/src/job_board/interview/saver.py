"""Where the interview graph keeps its steps: LangGraph's PostgreSQL saver, on a pool of its own.

Invariant: a row in these tables cannot make loading it run code. Pickle is off and the
serializer is strict: a saved value naming a type is built only when the type is in
``STATE_TYPES`` or on LangGraph's own list of safe types (dates, UUIDs, and its message and
command types among them), which no setting here narrows. Any other is left as its raw
fields, and LangGraph logs a warning once for each such type.

The migrations make the tables, and nothing here does (see
``tests/interview/test_checkpoint_tables.py``).
"""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Interrupt
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import make_url

from job_board.database import CONNECTION_LIMITS

# Every type a saved step names: a step naming any other fails the tests. Each is on
# LangGraph's own safe list as well; naming them here keeps them loading should a release
# drop one from it.
STATE_TYPES = (AIMessage, HumanMessage, ToolMessage, Interrupt)
# None kept open: a connection is made when a step is first saved or read, so the service
# starts, and answers its health check, while the database is down.
POOL_MIN_SIZE = 0
# A connection is held only while a step is saved, read or pruned, so a few serve every
# interview this process runs at once and every page that reads one.
POOL_MAX_SIZE = 4
# How long the pool tries again to connect by itself, before it leaves the next try to
# whoever asks next. At least the time a request waits for one of its connections, or it would
# wait on a pool that has stopped trying. Not more, since the pauses double: with the pool's
# own default of 300 seconds the next try may be two minutes away when the database is back.
RECONNECT_SECONDS = 30
POOL_NAME = "interview-saver"  # for psycopg's own log lines

type SaverPool = AsyncConnectionPool[AsyncConnection[DictRow]]


def libpq_url(database_url: str) -> str:
    """The URL in the form psycopg takes, without SQLAlchemy's driver name."""
    return make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)


def saver_pool(database_url: str) -> SaverPool:
    """The saver's pool, not yet open: the lifespan opens it and closes it."""
    return AsyncConnectionPool(
        libpq_url(database_url),
        connection_class=AsyncConnection[DictRow],
        # After the limits, what the saver's queries need, as LangGraph's own
        # ``from_conn_string`` sets it.
        kwargs={
            **CONNECTION_LIMITS,
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
        },
        reconnect_timeout=RECONNECT_SECONDS,
        min_size=POOL_MIN_SIZE,
        max_size=POOL_MAX_SIZE,
        name=POOL_NAME,
        check=AsyncConnectionPool.check_connection,
        open=False,
    )


def interview_saver(pool: SaverPool) -> AsyncPostgresSaver:
    """The saver over ``pool``. LangGraph's takes the running loop when it is built, so it is
    built inside that loop.
    """
    serializer = JsonPlusSerializer(pickle_fallback=False, allowed_msgpack_modules=STATE_TYPES)
    return AsyncPostgresSaver(pool, serde=serializer)
