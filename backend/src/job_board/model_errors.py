"""Reading a failed request to Anthropic, and recording what it says of the person's key.

Shared by scoring and the interviewer, which both call the model on the
person's own key. A reason names the failure's kind and never quotes the
error's message, which may quote the request: the message is compared with a few
known openings and goes nowhere else.
"""

import re

import anthropic
import httpx2
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_key.failure import KeyFailure
from job_board.models import ModelKey

PROVIDER = "anthropic"  # the provider of every key the model is called on
# An error body's type or code is named only when it looks like one; its message never.
_CODE = re.compile(r"[a-z0-9_]{1,64}")
# How the message of a 400 opens when the account's prepaid balance is empty, and
# when a spending limit its owner set is reached, on the whole account or on the
# key's workspace. Anthropic documents no code for any, so if the wording changes
# they are read as a plain refusal again.
_EMPTY_BALANCE = "Your credit balance is too low"
_OWN_LIMIT_REACHED = (
    "You have reached your specified API usage limits",
    "You have reached your specified workspace API usage limits",
)
# The code of the 429 an account gets for the rest of the month once it has spent the
# most its usage tier allows. Its type is that of a rate limit, which passes in a minute.
_TIER_CAP_REACHED = "enforced_spend_limit_reached"


def _never_connected(error: BaseException) -> bool:
    """Whether the request ran out of time before it had a connection to go out on.

    The client reports that and a slow reply as one kind of error, and LangChain
    wraps it in its own: only the error at the bottom tells the two apart.
    """
    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, httpx2.ConnectTimeout):
        cause = cause.__cause__
    return cause is not None


def failure_reason(error: anthropic.APIError | TimeoutError) -> tuple[str, KeyFailure | None]:
    """The reason a failed request stops the work, and what it says of the key.

    A ``TimeoutError`` is the caller's own limit on the whole request, which a
    reply that keeps arriving passes without the client giving up.
    """
    if isinstance(error, TimeoutError):
        return "timed-out", None
    if isinstance(error, anthropic.APITimeoutError):  # a kind of connection error
        return "connection-error" if _never_connected(error) else "timed-out", None
    if isinstance(error, anthropic.APIConnectionError):
        return "connection-error", None
    if not isinstance(error, anthropic.APIStatusError):
        return f"unexpected: {type(error).__name__}", None
    status = error.status_code
    if status == 401:
        return "rejected", "rejected"
    if status == 403:
        return "not-permitted", "not-permitted"
    if status == 404:
        # Most likely this app names a model Anthropic no longer serves, which is no
        # fault of the key: the key is left as it is and the operator is told.
        return "model-not-found", None
    if status == 402:  # the SDK has no class of its own for it
        return "no-credit", "no-credit"
    if status == 408:
        return "timed-out", None
    if status == 429:
        capped = error.error_code == _TIER_CAP_REACHED
        return "spend-limit" if capped else "rate-limited", None
    if status >= 500:
        return "server-error", None
    if status == 400 and isinstance(error.api_message, str):  # as the body gave it, if it did
        if error.api_message.startswith(_EMPTY_BALANCE):
            return "no-credit", "no-credit"
        if error.api_message.startswith(_OWN_LIMIT_REACHED):
            return "spend-limit", None  # it lifts by itself, so the key is still a working one
    codes = [code for code in (error.type, error.error_code) if code and _CODE.fullmatch(code)]
    return f"refused-{status}" + (f" ({', '.join(codes)})" if codes else ""), None


async def mark_key_failure(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    sealed_key: bytes,
    failure: KeyFailure,
) -> None:
    """Record the key's failure, unless the person has saved another key meanwhile."""
    async with sessionmaker() as session, session.begin():
        await session.execute(
            update(ModelKey)
            .where(
                ModelKey.person_id == person_id,
                ModelKey.provider == PROVIDER,
                ModelKey.sealed_key == sealed_key,
                ModelKey.failure.is_(None),
            )
            .values(failure=failure, failed_at=func.now())
        )
