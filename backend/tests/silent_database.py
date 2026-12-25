"""A way to the database that answers, and then falls silent, as a server that hangs does.

Unlike a port that never answers, it leaves the engine a connection that worked
a moment ago, which the driver takes far longer to give up.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import URL, make_url


class Relay:
    """Passes everything between the engine and the database, until told otherwise."""

    def __init__(self, database: URL) -> None:
        self._database = database
        self._silent = False
        self._away = False
        self._over = asyncio.Event()
        self.url = database

    def fall_silent(self) -> None:
        """From now on nothing is passed on, no new connection is answered, and none is closed."""
        self._silent = True

    def turn_away(self) -> None:
        """Until ``let_in``, a new connection is closed at once, as while a server restarts."""
        self._away = True

    def let_in(self) -> None:
        self._away = False

    def hang_up(self) -> None:
        """Closes each connection held, so that what waits on it ends."""
        self._over.set()

    @asynccontextmanager
    async def listening(self) -> AsyncIterator[Relay]:
        server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.url = self._database.set(host="127.0.0.1", port=server.sockets[0].getsockname()[1])
        try:
            yield self
        finally:
            self.hang_up()
            server.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._silent:
            await self._over.wait()
        if self._silent or self._away:
            writer.close()
            return
        from_database, to_database = await asyncio.open_connection(
            self._database.host, self._database.port
        )
        await asyncio.gather(
            self._pass_on(reader, to_database), self._pass_on(from_database, writer)
        )

    async def _pass_on(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                if self._silent:
                    await self._over.wait()
                    break
                writer.write(data)
                await writer.drain()
        except ConnectionError:
            pass  # one side has gone, and the other is closed below
        finally:
            writer.close()


@asynccontextmanager
async def database_that_can_fall_silent(database_url: str) -> AsyncIterator[Relay]:
    async with Relay(make_url(database_url)).listening() as relay:
        yield relay
