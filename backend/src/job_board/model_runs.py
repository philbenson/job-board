"""The runs that ask a model on a person's own key: tasks of the service, each outliving its route.

Invariant: one registry per application holds every such run, whatever it is
for, so that shutdown waits one grace for all of them together. A run records
its own end, whether it finished, failed or was cut off.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any

from fastapi import Request

# How long shutdown waits for the runs in flight before it cancels them: enough
# for most model calls to come back and for what they gave to be saved. A run still
# going then is cut off, recorded as interrupted and started again by the person,
# rather than killed by the host while it still reads as running. The grace runs after
# uvicorn's 30-second wait for requests (Dockerfile) and before the interview saver's
# connections close, 5 seconds at most: 55 for the three. A run cut off just as its
# reply came counts it first, for 3 more at most (WRITE_SECONDS in
# usage/counting.py), and the 58 must stay under maxShutdownDelaySeconds in
# render.yaml, 60.
SHUTDOWN_GRACE_SECONDS = 20.0


class ModelRuns:
    """The runs this process has started and not yet seen end, one registry per application."""

    def __init__(self, *, grace_seconds: float = SHUTDOWN_GRACE_SECONDS) -> None:
        self._grace_seconds = grace_seconds
        # Held here so a running task is never collected before it ends.
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, run: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(run)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def settle(self) -> None:
        """Waits for every run started so far to end."""
        if self._tasks:
            await asyncio.wait(set(self._tasks))

    async def stop(self) -> None:
        """Waits out the grace, then cancels every run still going and waits for them to end."""
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=self._grace_seconds)
        pending = set(self._tasks)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def model_runs(request: Request) -> ModelRuns:
    """The application's registry, for a route that starts a run."""
    runs: ModelRuns = request.app.state.model_runs
    return runs
