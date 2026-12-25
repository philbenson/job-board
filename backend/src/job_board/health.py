"""The health route.

Invariant: ``GET /health`` tells the truth about the database within a bounded
time and never says why it failed. Error messages carry hosts, ports and
sometimes credentials, so neither the response nor the log repeats them.

Anybody may ask, signed in or not, so requests that come together share one
question to the database. With one each, a crowd would take every connection the
service has, and the host, told that the database is out of reach, would restart it.
"""

import asyncio
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

HEALTH_CHECK_TIMEOUT_SECONDS = 2.0  # a probe answers promptly; a database this slow counts as down

logger = logging.getLogger(__name__)
router = APIRouter()


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unreachable"]


OK = Health(status="ok", database="ok")
UNAVAILABLE = Health(status="unavailable", database="unreachable")


def get_engine(request: Request) -> AsyncEngine:
    engine: AsyncEngine = request.app.state.engine
    return engine


class DatabaseProbe:
    """Asks the database one question at a time, whose answer goes to all who wait for it.

    An answer is given as soon as it is known, and a request made after that puts a
    question of its own, so a "yes" is never older than the request. A "no" can be of a
    question put before it: a request that joins one shares what is left of its two seconds.
    """

    def __init__(self) -> None:
        self._answer: asyncio.Future[Exception | None] | None = None
        # Every question whose connection is not back yet, for the shutdown to wait for.
        self.asking: set[asyncio.Task[None]] = set()

    async def failure(self, engine: AsyncEngine) -> Exception | None:
        """What kept the database from answering, or None."""
        if self._answer is None or self._answer.done():
            self._answer = self._ask(engine)
        # Shielded, or a request that is given up would take the answer from the others.
        return await asyncio.shield(self._answer)

    def _ask(self, engine: AsyncEngine) -> asyncio.Future[Exception | None]:
        loop = asyncio.get_running_loop()
        answer: asyncio.Future[Exception | None] = loop.create_future()
        asking = loop.create_task(_put_the_question(engine, answer))

        def give_up() -> None:
            # The driver takes ten seconds more to let go of a statement whose
            # database has fallen silent. The answer does not wait for that.
            _settle(answer, TimeoutError())
            asking.cancel()

        ceiling = loop.call_later(HEALTH_CHECK_TIMEOUT_SECONDS, give_up)

        def ended(_asking: asyncio.Task[None]) -> None:
            ceiling.cancel()
            self.asking.discard(asking)

        self.asking.add(asking)
        asking.add_done_callback(ended)
        return answer


def database_probe(request: Request) -> DatabaseProbe:
    probe: DatabaseProbe = request.app.state.database_probe
    return probe


@router.get("/health", response_model=Health, responses={503: {"model": Health}})
async def health(
    engine: Annotated[AsyncEngine, Depends(get_engine)],
    probe: Annotated[DatabaseProbe, Depends(database_probe)],
) -> JSONResponse:
    if await probe.failure(engine) is not None:
        return JSONResponse(status_code=503, content=UNAVAILABLE.model_dump())
    return JSONResponse(content=OK.model_dump())


async def _put_the_question(engine: AsyncEngine, answer: asyncio.Future[Exception | None]) -> None:
    """Never raises: that would reach nobody but asyncio, which logs a failure with its text."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
            _settle(answer, None)
    except Exception as failure:
        _settle(answer, failure)


def _settle(answer: asyncio.Future[Exception | None], failure: Exception | None) -> None:
    """Gives the answer and logs a failure, once, unless it was given already."""
    if answer.done():
        return
    if failure is not None:
        logger.warning("database health check failed: %s", type(failure).__name__)
    answer.set_result(failure)
