"""The settings, and a session of the database, for any route that needs them.

Both come from the application's state, which ``app.py`` fills.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.settings import Settings


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session for one request, closed when the request ends.

    Nothing is committed here: what writes commits its own work, so a request
    that only reads writes nothing. It may still lock a row, as the read of how
    a lead stands does, and the lock goes with the session.
    """
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session
