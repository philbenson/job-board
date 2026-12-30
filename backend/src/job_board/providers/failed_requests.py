"""What every provider's failed requests share: silences, unreadable answers and refusals.

Invariant: a reason is made of fixed words, a status, codes that look like codes and the
names of errors' classes, never of an error's message, which may quote the request. It is
written to a table, a log and an answer.
"""

import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from json import JSONDecodeError

import httpx2

_CODE = re.compile(r"[a-z0-9_]{1,64}")

log = logging.getLogger(__name__)


class UnreadableReply(Exception):
    """A request answered as a success, with what its client could not read.

    Holds the name of the class of the client's own error alone: its message may quote the reply.
    The fault may be this service's own, as when a client's package does not know a new
    kind of reply. So it has a reason of its own, by which the operator hears of a repeat.
    """

    reason = "unreadable-reply"


class NotJson(UnreadableReply):
    """Half a reply, or a gateway's page.

    A page that says it is HTML is a plain ``UnreadableReply`` for Anthropic and OpenAI:
    their clients hand it over as text, which their packages trip on as on a reply they do
    not know.
    """

    reason = "server-error"  # the reason of the same page when it is sent as a 502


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
    """The clients report that and a slow reply as one kind of error, and LangChain wraps
    it in its own: only the error at the bottom tells the two apart.
    """
    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, httpx2.ConnectTimeout):
        cause = cause.__cause__
    return cause is not None


def blocked(status: int) -> str:
    """The reason for a 401, a 402 or a 403 that is not the provider's own answer.

    Whatever stands in front of a provider's API judges the address of the server that
    asked, so this would meet every request of everybody's.
    """
    return f"blocked-{status}"


def refused(status: int, *codes: object) -> str:
    named = [code for code in codes if isinstance(code, str) and _CODE.fullmatch(code)]
    return f"refused-{status}" + (f" ({', '.join(named)})" if named else "")
