"""What ended a run that asks a model on a person's key, read the same way for every such run.

Invariant: nothing here gives an error's own words, which may quote the request
and with it the person's data. A failure is one of the codes the tables and the
pages know, and the reason the log gives names no more than the kind of refusal
or the type of an error nobody expected.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_errors import failure_reason, mark_key_failure
from job_board.model_key.saved_key import SavedKey
from job_board.model_key.sealing import SealBroken, SealedUnderAnotherKey
from job_board.on_request.failures import (
    INTERVIEW_FAILURES,
    EmptyReply,
    InterviewFailure,
    KeyGone,
    ModelDeclined,
    ReplyCutOff,
    ReplyTimedOut,
)
from job_board.providers.failed_requests import UnreadableReply
from job_board.providers.provider import Provider


def _stored(reason: str) -> InterviewFailure:
    """The stored code for a reason ``failure_reason`` gives, without its details.

    A spending limit, one the person set or the monthly one of their usage tier,
    is ``no-credit`` too, and the page's sentence for it names all three: each way
    their account will pay for no more just now. Only the key differs, left
    unmarked because a limit lifts by itself.

    A reply that could not be read is ``server-error``: the page has nothing else to
    say of it, and what the operator needs is in the log.
    """
    if reason == "spend-limit":
        return "no-credit"
    if reason == UnreadableReply.reason:
        return "server-error"
    if reason.startswith("refused-"):
        return "refused"
    for code in INTERVIEW_FAILURES:
        if reason == code:
            return code
    return "unexpected"


def run_failure(provider: Provider, error: Exception) -> tuple[InterviewFailure, str]:
    """The stored code for what ended a run, and the reason the log gives."""
    code: InterviewFailure
    match error:
        case SealedUnderAnotherKey():
            code = "not-sealed-here"
        case SealBroken():
            code = "unopenable"
        case ReplyCutOff() | ModelDeclined() | EmptyReply() | ReplyTimedOut() | KeyGone():
            code = error.code
        case _ if isinstance(error, provider.errors()):
            reason, _ = failure_reason(provider, error)
            return _stored(reason), reason
        case _:
            return "unexpected", f"unexpected: {type(error).__name__}"
    return code, code


@asynccontextmanager
async def marking_a_failed_key(
    sessionmaker: async_sessionmaker[AsyncSession], person_id: int, key: SavedKey
) -> AsyncIterator[None]:
    """Marks the person's key when its provider refuses it inside, and lets the error go on."""
    try:
        yield
    except key.provider.errors() as error:
        _, key_failure = failure_reason(key.provider, error)
        if key_failure is not None:
            await mark_key_failure(sessionmaker, person_id, key, key_failure)
        raise
