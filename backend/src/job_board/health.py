"""The health route.

Invariant: ``GET /health`` tells the truth about the database within a bounded
time and never says why it failed. Error messages carry hosts, ports and
sometimes credentials, so neither the response nor the log repeats them.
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

type Probe = asyncio.Task[Exception | None]  # gives what kept the database from answering


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unreachable"]


OK = Health(status="ok", database="ok")
UNAVAILABLE = Health(status="unavailable", database="unreachable")


def get_engine(request: Request) -> AsyncEngine:
    engine: AsyncEngine = request.app.state.engine
    return engine


def health_probes(request: Request) -> set[Probe]:
    """Every probe of the application that has not ended, for its shutdown to wait for."""
    probes: set[Probe] = request.app.state.health_probes
    return probes


@router.get("/health", response_model=Health, responses={503: {"model": Health}})
async def health(
    engine: Annotated[AsyncEngine, Depends(get_engine)],
    probes: Annotated[set[Probe], Depends(health_probes)],
) -> JSONResponse:
    # A task, since the driver takes ten seconds more to let go of a statement
    # whose database has fallen silent. The answer does not wait for that.
    probe = asyncio.create_task(_failure_to_answer(engine))
    probes.add(probe)
    probe.add_done_callback(probes.discard)
    try:
        await asyncio.wait({probe}, timeout=HEALTH_CHECK_TIMEOUT_SECONDS)
        failure = probe.result() if probe.done() else TimeoutError()
    finally:
        probe.cancel()  # does nothing to one that has ended
    if failure is not None:
        logger.warning("database health check failed: %s", type(failure).__name__)
        return JSONResponse(status_code=503, content=UNAVAILABLE.model_dump())
    return JSONResponse(content=OK.model_dump())


async def _failure_to_answer(engine: AsyncEngine) -> Exception | None:
    """What kept the database from answering, or None; never raised.

    Raised in a probe that was given up, it would reach nobody but asyncio, which
    logs it with its text.
    """
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as failure:
        return failure
    return None
