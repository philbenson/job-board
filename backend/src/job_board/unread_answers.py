"""The end of a connection whose reader has stopped taking the answer it asked for.

Invariant: a connection that owes its reader bytes, and waits for nothing else, is
ended once the reader has taken none for ``LONGEST_STILL_SECONDS``, and within a
quarter more than that. The limit is on standing still, not on how long an answer
takes: a reader who goes on taking it, down to about 2 KB a second, is never cut
off here. uvicorn 0.54 has no such limit. The unread answer would stay in the memory
of the one process everybody uses, and so would the connection, for as long as a
stranger liked.

The connection is aborted and not closed. Closing waits until everything written
has been taken, which is what the reader is not doing.

A reader that takes a little in each period still keeps its answer and its
connection. A stranger can do that on purpose, and nothing here tells them from
somebody on a very slow line.
"""

import asyncio
import fcntl
import struct
import sys
import termios

from uvicorn.protocols.http.h11_impl import H11Protocol

# Bytes count as taken once the reader's system says it has room for more, and for a
# program that reads slowly it says so in steps. macOS 15.5 was the coarsest seen, at
# 520 KB: at 2 KB a second, that is silence for four minutes and twenty seconds.
LONGEST_STILL_SECONDS = 300.0


class UnreadAnswerLimit(H11Protocol):
    """uvicorn's own protocol, with the limit. ``--http`` names it.

    Each look at the connection compares what is still to be taken with what was at
    the last one. The two can be compared only while nothing more is written, which
    is while the transport has asked for a pause, or once it is closing. At other
    times uvicorn's own limit on an idle connection closes it, or an answer is
    being made.
    """

    _next_look: asyncio.TimerHandle | None = None
    _paused = False
    _left = 0
    _same_since = 0.0

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self._look_later()

    def connection_lost(self, exc: Exception | None) -> None:
        if self._next_look is not None:
            self._next_look.cancel()  # or it would hold the ended connection in memory
        super().connection_lost(exc)

    def pause_writing(self) -> None:
        self._paused = True
        super().pause_writing()

    def resume_writing(self) -> None:
        self._paused = False
        self._left = 0  # the next pause may begin at the same number
        super().resume_writing()

    def _look_later(self) -> None:
        self._next_look = self.loop.call_later(LONGEST_STILL_SECONDS / 10, self._look)

    def _look(self) -> None:
        closing = self.transport.is_closing()
        left = untaken(self.transport) if self._paused or closing else 0
        now = self.loop.time()
        if left != self._left:
            self._left = left
            self._same_since = now
        elif left and now - self._same_since >= LONGEST_STILL_SECONDS:
            self.transport.abort()
            return
        if left or not closing:
            self._look_later()


def untaken(transport: asyncio.Transport) -> int:
    """How many bytes the reader has yet to take, or 0 once the service holds none of them."""
    left = transport.get_write_buffer_size()
    if left and sys.platform == "linux":
        # Linux asks for more only when a third of what it holds itself is gone, up
        # to a megabyte or so. Without its part, a slow reader would seem to have
        # stopped.
        end = transport.get_extra_info("socket")
        answer = fcntl.ioctl(end.fileno(), termios.TIOCOUTQ, bytes(struct.calcsize("i")))
        left += struct.unpack("i", answer)[0]
    return left
