"""How often one person may have a model key checked with its provider.

Each check is a request to the provider from the service's own address, and its
answer says whether a key is live, so checks are limited per person: one at a
time, and at most ten in any rolling hour. A check lasts until its key is refused
or written, so two saves of one person's never write at once in one process, and
Remove can tell that a key may still be written. Only checks that go to a provider
are counted; a key refused as malformed never gets here.

The counts are kept in this process's memory. A service run as several
processes keeps one count in each, so it lets each person check that many
times as many keys. Nothing here touches the database, so nothing is held
there while a check runs.

A person is known here by the id Clerk gives their account, not by their row's:
one who deletes their data and comes back has a new row, and the hour would
start again. So that id outlives a deletion here, with the times of the checks
made in the hour before it. Both are in this memory alone, and go at the first
check anyone asks for once the last of theirs is an hour old, or with the
process.

The service runs on one event loop, and nothing here awaits, so a check and
its admission happen with no other request in between: no lock is needed.
"""

import time
from collections import deque
from collections.abc import Callable
from datetime import timedelta
from typing import Literal

CHECKS_PER_HOUR = 10
WINDOW_SECONDS = 3600.0

LimitReason = Literal["check-running", "too-many-checks"]


class CheckLimits:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._running: set[str] = set()
        # The times of each person's checks in the last hour, oldest first.
        self._recent: dict[str, deque[float]] = {}

    def admit(self, clerk_user_id: str) -> LimitReason | None:
        """Start a check for this person, or say why not.

        ``done`` must follow a start, once the key is refused or written.
        """
        self._forget_before(self._clock() - WINDOW_SECONDS)
        if clerk_user_id in self._running:
            return "check-running"
        recent = self._recent.setdefault(clerk_user_id, deque())
        if len(recent) >= CHECKS_PER_HOUR:
            return "too-many-checks"
        recent.append(self._clock())
        self._running.add(clerk_user_id)
        return None

    def until_the_next(self, clerk_user_id: str) -> timedelta:
        """How long until this person, now refused for too many checks, may have another."""
        oldest = self._recent[clerk_user_id][0]
        return timedelta(seconds=oldest + WINDOW_SECONDS - self._clock())

    def running(self, clerk_user_id: str) -> bool:
        return clerk_user_id in self._running

    def done(self, clerk_user_id: str) -> None:
        self._running.discard(clerk_user_id)

    def __len__(self) -> int:
        """How many people are remembered: those with a check in the hour
        before the last one anyone asked for.
        """
        return len(self._recent)

    def _forget_before(self, cutoff: float) -> None:
        for clerk_user_id in list(self._recent):
            recent = self._recent[clerk_user_id]
            while recent and recent[0] <= cutoff:
                recent.popleft()
            if not recent:
                del self._recent[clerk_user_id]
