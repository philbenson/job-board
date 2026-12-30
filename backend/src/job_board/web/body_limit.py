"""A cap on the size of every request body, and on the time it takes to arrive, applied
before anything reads it.

Invariant: no route runs with a body over its cap, or with part of one. A body
declared larger than the cap is refused at once, unread. Any other body is read
here, counting its bytes as they arrive, and refused as soon as it passes the
cap; only a body read in full under the cap reaches the app, which then reads
it from here. So the refusal comes before the sign-in check, and costs at most
the cap in memory per request, which a route reading the body would hold anyway.
It costs that for ``LONGEST_ARRIVAL_SECONDS`` at most: uvicorn has no limit on how
long a body takes, so a sender who stops half way, signed in or not, would hold a
connection for as long as they like.

The one exception is a method and path in ``READS_ITS_OWN_BODY``: its route
takes a body larger than this cap, so it is passed through unread, and the
route checks the sign-in before it reads a byte, and caps the body and the time
it may take itself.

Render's documentation, read on 2026-12-24, gives no limit on a request's body,
so this is the cap.
"""

import asyncio
import json

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Above any body a route here takes; the longest is a resume text save, about 60 KB.
LARGEST_BODY_BYTES = 64 * 1024
# A body at the cap arrives in this at 2 KB a second, slower than any connection
# that could load the pages.
LONGEST_ARRIVAL_SECONDS = 30.0
TOO_SLOW = json.dumps({"detail": "The request body took too long to arrive."}).encode()
TOO_LARGE = json.dumps({"detail": "The request body is too large."}).encode()
# Routes that read and cap their own bodies, matched exactly on the path the
# router matches, with any root path taken off: a resume upload
# runs to 5 MiB, so buffering it here would read it before the sign-in check.
READS_ITS_OWN_BODY = frozenset({("PUT", "/resume")})


class BodyLimit:
    def __init__(
        self, app: ASGIApp, longest_arrival_seconds: float = LONGEST_ARRIVAL_SECONDS
    ) -> None:
        self.app = app
        self.longest_arrival_seconds = longest_arrival_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (scope["method"], route_path(scope)) in READS_ITS_OWN_BODY:
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > LARGEST_BODY_BYTES:
            await refuse(send, 413, TOO_LARGE)
            return

        chunks: list[bytes] = []
        size = 0
        more = True
        try:
            async with asyncio.timeout(self.longest_arrival_seconds):
                while more and size <= LARGEST_BODY_BYTES:
                    message = await receive()
                    if message["type"] != "http.request":
                        return  # the client went away before sending the whole body
                    chunks.append(message.get("body", b""))
                    size += len(chunks[-1])
                    more = message.get("more_body", False)
        except TimeoutError:
            # Closed, or the sender could go on as slowly on the same connection.
            await refuse(send, 408, TOO_SLOW, (b"connection", b"close"))
            return
        if size > LARGEST_BODY_BYTES:
            await refuse(send, 413, TOO_LARGE)
            return

        whole: Message | None = {"type": "http.request", "body": b"".join(chunks)}

        async def replay() -> Message:
            nonlocal whole
            if whole is not None:
                message, whole = whole, None
                return message
            return await receive()  # after the body, only a disconnect is left to hear

        await self.app(scope, replay, send)


def route_path(scope: Scope) -> str:
    """The path the router matches: the scope's path with the root path taken off.

    A copy of Starlette's get_route_path (starlette/_utils.py), which is private.
    Served under a root path, the scope's path starts with it, and the router
    matches what follows.
    """
    path: str = scope["path"]
    root_path: str = scope.get("root_path", "")
    if not root_path or not path.startswith(root_path):
        return path
    if path == root_path:
        return ""
    if path[len(root_path)] == "/":
        return path[len(root_path) :]
    return path


async def refuse(send: Send, status: int, answer: bytes, *headers: tuple[bytes, bytes]) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(answer)).encode()),
                *headers,
            ],
        }
    )
    await send({"type": "http.response.body", "body": answer})
