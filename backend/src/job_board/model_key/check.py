"""Checking a model key with its provider before it is saved.

Invariant: the key goes only to its provider's API, as the request's only
credential. No outcome, log line or exception from here carries it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

import httpx2

from job_board.providers.provider import KeyRefusal, Provider

# The whole check, retries included. The client waits before each of them for as long as the
# provider tells it to.
CHECK_CEILING_SECONDS = 25.0

CheckOutcome = Literal["accepted", "unavailable"] | KeyRefusal
KeyChecker = Callable[[str], Awaitable[CheckOutcome]]

logger = logging.getLogger(__name__)


async def check_key(
    provider: Provider, key: str, *, http_client: httpx2.AsyncClient | None = None
) -> CheckOutcome:
    """``http_client`` is for the tests, which hand in a fake transport."""
    # Before the limit, which is for the provider's answer and which a slow load could
    # use up, and in a thread: the event loop has everybody else's requests to answer.
    await asyncio.to_thread(provider.load_client)
    try:
        async with asyncio.timeout(CHECK_CEILING_SECONDS):
            await provider.confirm_key(key, http_client)
    except Exception as failure:
        refusal = provider.key_refusal(failure)
        if refusal is None:
            # Only the class is logged: a message may carry the key.
            logger.warning("model key check had no answer: %s", type(failure).__name__)
            return "unavailable"
        if refusal == "model-not-found":
            # A wrong name of the model gets this answer for every key, so the operator then
            # sees this line at every check.
            logger.warning("model key check answered 404: %s", type(failure).__name__)
        if refusal == "country-refused":
            # Nobody can save a key of this provider's, so no run will fail and say it.
            logger.error(
                "this service's country is not served by %s: %s",
                provider.name,
                type(failure).__name__,
            )
        return refusal
    return "accepted"


def get_key_checker() -> KeyChecker | None:
    """None stands for ``check_key`` with the key's own provider. The tests put a checker in its
    place.
    """
    return None
