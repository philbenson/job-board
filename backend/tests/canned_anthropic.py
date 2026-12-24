"""A local HTTP server that answers like Anthropic's Messages API, from canned replies.

The real model factory is pointed at it through its base URL, so the tests
drive the real client and LangChain's handling of each answer while no request
leaves the machine.
"""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from job_board.providers.anthropic import MODEL as CHECK_MODEL


@dataclass
class Received:
    path: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class Reply:
    status: int
    body: dict[str, Any]


def message(text: str | None, *, stop_reason: str = "end_turn") -> Reply:
    """A reply that ends for ``stop_reason``, its text block ``text``, none when None.

    Thinking is always on for this model and its text is asked to be left out,
    so every reply opens with a thinking block holding only its signature.
    """
    thinking = {"type": "thinking", "thinking": "", "signature": "c2lnbmVk"}
    content = [thinking] if text is None else [thinking, {"type": "text", "text": text}]
    return Reply(
        200,
        {
            "id": "msg_canned",
            "type": "message",
            "role": "assistant",
            "model": CHECK_MODEL,
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
    )


def rating(score: int, reason: str, **details: Any) -> Reply:
    return message(json.dumps({"score": score, "reason": reason, **details}))


# What Anthropic says, with a 400, of a prepaid balance that is empty and of a limit the person
# set, on their whole account or on the one workspace the key belongs to.
EMPTY_BALANCE = (
    "Your credit balance is too low to access the Anthropic API. "
    "Please go to Plans & Billing to upgrade or purchase credits."
)
OWN_LIMIT = (
    "You have reached your specified API usage limits. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
WORKSPACE_LIMIT = (
    "You have reached your specified workspace API usage limits. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
# What it says, with a 429 of the type every rate limit has, of the most the account's usage tier
# may spend in a month, and the code it documents for telling the two apart.
TIER_CAP = (
    "You have reached your API usage limits: your organization has crossed its monthly API usage "
    "threshold, set based on your organization's API tier. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
TIER_CAP_CODE = "enforced_spend_limit_reached"


def error(
    status: int, kind: str, said: object = "refused in a test", code: str | None = None
) -> Reply:
    """An error reply whose message is ``said``, or that holds no message when None.

    ``code`` is the one its details give, and without it there are no details.
    """
    body: dict[str, object] = {"type": kind}
    if said is not None:
        body["message"] = said
    if code is not None:
        body["details"] = {"error_code": code}
    return Reply(status, {"type": "error", "error": body})


@dataclass
class CannedAnthropic:
    """Answers each request with the next reply, the last one again once they run out."""

    url: str
    replies: list[Reply] = field(default_factory=list)
    received: list[Received] = field(default_factory=list)

    def answer(self, request: Received) -> Reply:
        self.received.append(request)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


@contextmanager
def canned_anthropic(*replies: Reply, keeps_open: bool = False) -> Iterator[CannedAnthropic]:
    """Serve ``replies`` in turn.

    With ``keeps_open`` each connection is left open for another request, as
    Anthropic leaves it, unless the request asks for it to be closed.
    """
    canned = CannedAnthropic(url="", replies=list(replies))

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1" if keeps_open else "HTTP/1.0"

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            reply = canned.answer(
                Received(self.path, {name.lower(): v for name, v in self.headers.items()}, body)
            )
            encoded = json.dumps(reply.body).encode()
            self.send_response(reply.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: Any) -> None:
            pass  # the test's own output stays readable

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    canned.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield canned
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
