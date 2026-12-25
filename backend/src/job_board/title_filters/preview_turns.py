"""Turns for judging a preview, one at a time.

A preview puts every open title still to be rated to the person's search, and
judges those inside it twice, in a thread that shares the interpreter with
every other request, so a few at once slow the whole service and its health
check with it. One is judged at a time, a few wait for a turn, each for a
while, one person has one preview in it, and past any of these the preview is
refused as busy.

Nothing can stop a thread. A preview whose request is cancelled is still being
judged, so its place is freed when the thread ends and not when the request does.
"""

import asyncio
import logging
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


class PreviewBusy(Exception):
    """The preview was refused: too many wait, the person has one already, or no turn came."""


def _busy(bound: str) -> PreviewBusy:
    logger.warning("filter preview refused as busy: %s", bound)
    return PreviewBusy(bound)


@dataclass
class PreviewTurns:
    """Judges previews one at a time, each in a thread.

    Invariant: a preview counts in ``_holding`` and its person in ``_people``
    from the moment it is let wait until it is refused for no turn, cancelled
    while it waits, or its thread has ended, and on every one of those paths
    it is freed, once.
    """

    waiting_previews: int = 2
    # A judging takes half a second at 10,000 postings, and under a second for a
    # full profile (``scoring.selection`` says what that is). The page gives up
    # on its answer after 15 seconds.
    turn_wait_seconds: float = 5
    _one_at_a_time: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(1), init=False
    )
    _holding: int = field(default=0, init=False)  # the preview being judged and those waiting
    _people: set[Hashable] = field(default_factory=set, init=False)

    async def judged[Found](self, person: Hashable, judge: Callable[[], Found]) -> Found:
        """What ``judge`` answers, run in a thread when its turn comes.

        Raises ``PreviewBusy``, logged with the bound that refused it.
        """
        if person in self._people:
            raise _busy("that person's preview is already judged or waiting")
        if self._holding > self.waiting_previews:
            raise _busy(f"{self.waiting_previews} previews already wait for a turn")
        self._holding += 1
        self._people.add(person)
        try:
            async with asyncio.timeout(self.turn_wait_seconds):
                await self._one_at_a_time.acquire()
        except TimeoutError:
            self._leave(person)
            raise _busy(f"no turn came within {self.turn_wait_seconds} seconds") from None
        except BaseException:
            self._leave(person)
            raise

        def ended(_: object = None) -> None:
            self._one_at_a_time.release()
            self._leave(person)

        try:
            judging = asyncio.get_running_loop().run_in_executor(None, judge)
        except BaseException:
            ended()
            raise
        judging.add_done_callback(ended)
        # Shielded, so cancelling this wait leaves the future to end with its thread.
        return await asyncio.shield(judging)

    def _leave(self, person: Hashable) -> None:
        self._holding -= 1
        self._people.discard(person)
