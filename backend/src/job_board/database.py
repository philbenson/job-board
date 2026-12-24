"""The database engine, and its sessions, one per request.

The service's engine and its session maker live on the application's state,
made and disposed of by the lifespan in ``app.py``.

Invariant: the text of a statement that fails holds none of its values. An
error nothing catches is written to the log, and the values may be what a
person looks for, or what they ask to be paid.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(address: str | URL) -> AsyncEngine:
    """The engine for a database that holds what people say of themselves."""
    return create_async_engine(address, pool_pre_ping=True, hide_parameters=True)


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
