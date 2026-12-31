"""A cap on the size of every request body, and on the time it takes to arrive, applied
before anything reads it.

Invariant: no route runs with a body over its cap, or with part of one. A body declared
over the cap is refused unread, and any other as soon as it passes the cap; only a whole
one reaches the app. So the refusal comes before the sign-in check, and a request holds no
more in memory than the cap and the part that passed it, but for the moment in which the
parts are joined. The rest of a body is waited for ``LONGEST_ARRIVAL_SECONDS`` at most:
uvicorn has no limit on how long one takes, so a sender who stops half way, signed in or
not, could hold a connection for good.

The one exception is a route in ``READS_ITS_OWN_BODY``, whose body is passed through
unread. That route checks the sign-in before it reads a byte, and caps the body and the
time it may take itself.

Render's documentation, read on 2026-12-24, gives no limit on a request's body,
so this is the cap.
"""

import asyncio
import json

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The longest body that a route here takes is a note on a job: 217,000 bytes with every field
# full of letters of three bytes each, such as Chinese. Only a full note of mostly emoji, at
# four bytes each, is over this, and refused. A document beside a job fits even then, at
# 245,000 bytes. These are of UTF-8: letters sent as ``\u`` escapes take two or three times as
# much, so the longest texts of them are refused.
LARGEST_BODY_BYTES = 256 * 1024
# A body at the cap arrives in this at about 9 KB a second. On a slower line the longest
# bodies are refused, and one of a few thousand letters still arrives.
LONGEST_ARRIVAL_SECONDS = 30.0
TOO_SLOW = json.dumps({"detail": "The request body took too long to arrive."}).encode()
TOO_LARGE = json.dumps({"detail": "The request body is too large."}).encode()
# Matched exactly. A resume upload runs to 5 MiB, which would be read here before the
# sign-in check.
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

        whole: Message | None
        try:
            async with asyncio.timeout(self.longest_arrival_seconds):
                whole = await arrived(receive)
        except TimeoutError:
            # Closed, or the sender could go on as slowly on the same connection.
            await refuse(send, 408, TOO_SLOW, (b"connection", b"close"))
            return
        except OverTheCap:
            await refuse(send, 413, TOO_LARGE)
            return
        if whole is None:
            return

        async def replay() -> Message:
            nonlocal whole
            if whole is not None:
                message, whole = whole, None
                return message
            return await receive()  # after the body, only a disconnect is left to hear

        await self.app(scope, replay, send)


class OverTheCap(Exception):
    """More of the body arrived than a route may have."""


async def arrived(receive: Receive) -> Message | None:
    """The whole body as one message, or None when the client went away before sending it all.

    The parts live in this call alone. Held any longer, they would be a second copy of the body
    for as long as its route runs, and a sender need not be signed in.
    """
    parts: list[bytes] = []
    size = 0
    more = True
    while more:
        message = await receive()
        if message["type"] != "http.request":
            return None
        parts.append(message.get("body", b""))
        size += len(parts[-1])
        if size > LARGEST_BODY_BYTES:
            raise OverTheCap
        more = message.get("more_body", False)
    return {"type": "http.request", "body": b"".join(parts)}


def route_path(scope: Scope) -> str:
    """The path the router matches: the scope's path with the root path taken off.

    A copy of Starlette's get_route_path (starlette/_utils.py), which is private.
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
