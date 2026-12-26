"""What every provider's failed requests share: silences, unreadable answers and refusals.

A reason is written to a table, a log and an answer, and an error's message may
quote the request. So a reason is made here of a status and of codes that look
like codes, and never of a message.
"""

import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from json import JSONDecodeError

import httpx2

# Named only when it looks like one.
_CODE = re.compile(r"[a-z0-9_]{1,64}")

log = logging.getLogger(__name__)


class UnreadableReply(Exception):
    """A request answered as a success, with what its client could not read.

    Holds the class of the client's own error alone, whose message may quote the
    reply. That reply may have been paid for, and the fault may be this service's
    own: a client's package that does not know a new kind of reply trips on each
    one. So it has a reason of its own, by which the operator hears of a repeat.
    """

    reason = "unreadable-reply"


class NotJson(UnreadableReply):
    """Half a reply, or a gateway's page: no reply of the provider's, however it is read.

    A page that says it is HTML is not among them for Anthropic and OpenAI. Their
    clients hand it over as text, which their packages trip on with the same kinds
    of error as on a reply they do not know, so it is an ``UnreadableReply``.
    """

    reason = "server-error"  # as that same page sent as a 502 is


class ReplyFailed(Exception):
    """A request answered as a success, with a reply that says it failed. Holds the code alone."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@contextmanager
def naming_an_unreadable_reply(
    errors: tuple[type[Exception], ...], make_the_request: Callable[[], object]
) -> Iterator[None]:
    """Raise ``UnreadableReply`` for what a client raises that is none of its own ``errors``.

    The clients check no answer that came as a success before they read it, so they
    raise whatever the reading runs into. A request that could not be made raises the
    same kinds of error, and is a fault of this service: so it is made again, unsent,
    and what that raises goes on as it is.
    """
    try:
        yield
    except errors:
        raise
    except Exception as error:
        make_the_request()
        kind = type(error).__name__
        log.warning("a reply that came could not be read: %s", kind)
        raise (NotJson if isinstance(error, JSONDecodeError) else UnreadableReply)(kind) from None


def never_connected(error: BaseException) -> bool:
    """Whether the request ran out of time before it had a connection to go out on.

    The clients report that and a slow reply as one kind of error, and LangChain
    wraps it in its own: only the error at the bottom tells the two apart.
    """
    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, httpx2.ConnectTimeout):
        cause = cause.__cause__
    return cause is not None


def blocked(status: int) -> str:
    """The reason for a 401 or a 403 that is not the provider's own answer.

    Whatever stands in front of a provider's API judges the address of the server that
    asked. So this says nothing of the key, nor, as ``refused`` may, of the one request:
    it would meet every request of everybody's.
    """
    return f"blocked-{status}"


def refused(status: int, *codes: object) -> str:
    named = [code for code in codes if isinstance(code, str) and _CODE.fullmatch(code)]
    return f"refused-{status}" + (f" ({', '.join(named)})" if named else "")
