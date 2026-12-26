"""A local HTTP server that answers a provider's client from canned replies.

A real model factory is pointed at it through its base URL, so the tests drive
the real client and LangChain's handling of each answer while no request leaves
the machine.
"""

import asyncio
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class Received:
    path: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class Reply:
    status: int
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)
    raw: bytes | None = None  # sent in place of ``body``, by an answer that is not whole JSON


@dataclass
class CannedServer:
    """Answers each request with the next reply, the last one again once they run out."""

    url: str
    replies: list[Reply] = field(default_factory=list)
    received: list[Received] = field(default_factory=list)
    connections: set[int] = field(default_factory=set)  # the ports of those now open to it

    def answer(self, request: Received) -> Reply:
        self.received.append(request)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    async def left_with(self, connections: int) -> bool:
        """Whether it comes down to so many open connections, which it hears of a moment late."""
        for _ in range(200):
            if len(self.connections) == connections:
                return True
            await asyncio.sleep(0.01)
        return False

    def hold_none_open(self) -> None:
        """Fails when a connection is still open once the test has all its answers.

        The wait is for the server's own threads, which end a moment after the reply
        that closes a connection. It stops at the last of them, so only a test that
        fails waits for the whole of it.
        """
        ends = time.monotonic() + 5
        while self.connections and time.monotonic() < ends:
            time.sleep(0.005)
        assert not self.connections, (
            f"connections left open to this server: {len(self.connections)}. Let the requests ask "
            "for the close, close the model before the server ends, or take keeps_open=True away"
        )


@contextmanager
def canned_server(*replies: Reply, keeps_open: bool = False) -> Iterator[CannedServer]:
    """Serve ``replies`` in turn.

    With ``keeps_open`` each connection is left open for another request, as a
    provider leaves it, unless the request asks for it to be closed. LangChain keeps
    Anthropic's connections for the whole process, past the event loop of the test
    that opened them, so a test of Anthropic's model keeps one open only when its
    requests ask for the close. One still open at the end fails the test.
    """
    canned = CannedServer(url="", replies=list(replies))

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1" if keeps_open else "HTTP/1.0"

        def setup(self) -> None:
            super().setup()
            canned.connections.add(self.client_address[1])

        def finish(self) -> None:
            super().finish()
            canned.connections.discard(self.client_address[1])

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            reply = canned.answer(
                Received(self.path, {name.lower(): v for name, v in self.headers.items()}, body)
            )
            encoded = json.dumps(reply.body).encode() if reply.raw is None else reply.raw
            self.send_response(reply.status)
            if "Content-Type" not in reply.headers:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            for name, value in reply.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

        do_GET = do_POST

        def log_message(self, format: str, *args: Any) -> None:
            pass  # the test's own output stays readable

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    canned.url = f"http://127.0.0.1:{server.server_address[1]}"
    # Its own wait is half a second, which each test would then spend on stopping it.
    waits = {"poll_interval": 0.01}
    thread = threading.Thread(target=server.serve_forever, kwargs=waits, daemon=True)
    thread.start()
    try:
        yield canned
        if keeps_open:
            canned.hold_none_open()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
