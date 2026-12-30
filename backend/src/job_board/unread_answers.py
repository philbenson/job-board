"""The end of a connection whose reader has stopped taking the answer it asked for.

Invariant: a connection for which this process still holds part of an answer is ended
once the reader has taken none for ``LONGEST_STILL_SECONDS``, and within a quarter more
than that. The limit is on standing still, not on how long an answer takes: a reader who
goes on taking it, down to about 2 KB a second, is never cut off here. uvicorn 0.54 has
no such limit.
Without one the unread answer would stay in the memory of the one process everybody
uses, for as long as a stranger liked.

Two connections are not ended here. One is that of a reader who takes a little in each
period: nothing tells a stranger who does it on purpose from somebody on a very slow
line. The other is one whose whole answer the system has taken into its own buffer, as
it does with a small one. uvicorn's limit on an idle connection ends that one, unless
the reader sends one more byte, which takes the limit away. It may then stay for as
long as its reader likes, and keeps nothing in this process but itself.
"""

import asyncio
import fcntl
import struct
import sys
import termios

from uvicorn.protocols.http.h11_impl import H11Protocol

# Bytes count as taken once the reader's system says it has room for more, and for a
# program that reads slowly it says so in steps. The coarsest seen were of 520 KB, on
# macOS 15.5: at 2 KB a second, that is silence for four minutes and twenty seconds.
LONGEST_STILL_SECONDS = 300.0


class UnreadAnswerLimit(H11Protocol):
    """uvicorn's own protocol, with the limit. ``--http`` names it."""

    _next_look: asyncio.TimerHandle | None = None
    _left = 0
    _same_since = 0.0

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self._look_later()

    def connection_lost(self, exc: Exception | None) -> None:
        if self._next_look is not None:
            self._next_look.cancel()  # or it would hold the ended connection in memory
        super().connection_lost(exc)

    def resume_writing(self) -> None:
        self._left = 0  # the next answer may leave the same number
        super().resume_writing()

    def _look_later(self) -> None:
        self._next_look = self.loop.call_later(LONGEST_STILL_SECONDS / 10, self._look)

    def _look(self) -> None:
        left = untaken(self.transport)
        now = self.loop.time()
        if left != self._left:
            self._left = left
            self._same_since = now
        elif left and now - self._same_since >= LONGEST_STILL_SECONDS:
            self.transport.abort()  # closing would wait for the reader to take the rest
            return
        # One that is closing, with nothing left to take, ends by itself.
        if left or not self.transport.is_closing():
            self._look_later()


def untaken(transport: asyncio.Transport) -> int:
    """How many bytes the reader has yet to take, or 0 once the service holds none of them."""
    left = transport.get_write_buffer_size()
    if left and sys.platform == "linux":
        # Linux takes more from this process only once a third of what it holds itself is
        # gone, up to a megabyte or so. Without counting that, a slow reader would seem to
        # have stopped.
        end = transport.get_extra_info("socket")
        answer = fcntl.ioctl(end.fileno(), termios.TIOCOUTQ, bytes(struct.calcsize("i")))
        left += struct.unpack("i", answer)[0]
    return left
