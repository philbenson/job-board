"""Checking a model key with its provider before it is saved.

What is asked is the provider's to say (``job_board.providers``): something
only a key that may use the model is given, and that costs the key's owner
nothing.

Invariant: the key goes only to its provider's API, as the request's only
credential. No outcome, log line or exception from here carries it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

import httpx2

from job_board.providers.provider import KeyRefusal, Provider

# The whole check, retries included: a provider may ask the client to wait before
# a retry, and the client would wait as long as it is told while the person waits.
CHECK_CEILING_SECONDS = 25.0

CheckOutcome = Literal["accepted", "unavailable"] | KeyRefusal
KeyChecker = Callable[[str], Awaitable[CheckOutcome]]

logger = logging.getLogger(__name__)


async def check_key(
    provider: Provider, key: str, *, http_client: httpx2.AsyncClient | None = None
) -> CheckOutcome:
    """What the provider makes of a key: accepted, refused and why, or no answer.

    ``http_client`` is for the tests, which hand in a fake transport.
    """
    # Before the limit, which is for the provider's answer and which a slow load could
    # use up, and in a thread: the event loop has everybody else's requests to answer.
    await asyncio.to_thread(provider.load_client)
    try:
        async with asyncio.timeout(CHECK_CEILING_SECONDS):
            await provider.ask_whether_the_key_works(key, http_client)
    except Exception as failure:
        refusal = provider.key_refusal(failure)
        if refusal is None:
            # Anything else is no answer. Only the class is logged: a message may
            # quote the request, and the request carries the key.
            logger.warning("model key check had no answer: %s", type(failure).__name__)
            return "unavailable"
        if refusal == "model-not-found":
            # A key that cannot see the model may be answered 404, but so is every
            # key when the model's name is wrong: the operator sees the second case
            # as every check warning alike. Only the status and class are logged.
            logger.warning("model key check answered 404: %s", type(failure).__name__)
        if refusal == "country-refused":
            # Nobody can save a key of this provider's then, so no run will fail and say it.
            logger.error(
                "this service's country is not served by %s: %s",
                provider.name,
                type(failure).__name__,
            )
        return refusal
    return "accepted"


def get_key_checker() -> KeyChecker | None:
    """None, for the check of the key's own provider; tests replace this with a checker."""
    return None
