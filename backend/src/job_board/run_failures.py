"""What ended a run that asks a model on a person's key, read the same way for every such run.

Invariant: nothing here gives an error's own words, which may quote the request
and with it the person's data. A failure is one of the codes the tables and the
pages know, and the reason the log gives names no more than the kind of refusal
or the type of an error nobody expected.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anthropic
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.interview.failures import (
    INTERVIEW_FAILURES,
    EmptyReply,
    InterviewFailure,
    ModelDeclined,
    ReplyCutOff,
)
from job_board.model_errors import failure_reason, mark_key_failure
from job_board.model_key.sealing import SealBroken, SealedUnderAnotherKey


def _stored(reason: str) -> InterviewFailure:
    """The stored code for a reason ``failure_reason`` gives, without its details.

    A spending limit, one the person set or the monthly one of their usage tier,
    is ``no-credit`` too, and the page's sentence for it names all three: each way
    their account will pay for no more just now. Only the key differs, left
    unmarked because a limit lifts by itself.
    """
    if reason == "spend-limit":
        return "no-credit"
    if reason.startswith("refused-"):
        return "refused"
    for code in INTERVIEW_FAILURES:
        if reason == code:
            return code
    return "unexpected"


def run_failure(error: Exception) -> tuple[InterviewFailure, str]:
    """The stored code for what ended a run, and the reason the log gives."""
    code: InterviewFailure
    match error:
        case SealedUnderAnotherKey():
            code = "not-sealed-here"
        case SealBroken():
            code = "unopenable"
        case ReplyCutOff() | ModelDeclined() | EmptyReply():
            code = error.code
        case anthropic.APIError():
            reason, _ = failure_reason(error)
            return _stored(reason), reason
        case _:
            return "unexpected", f"unexpected: {type(error).__name__}"
    return code, code


@asynccontextmanager
async def marking_a_failed_key(
    sessionmaker: async_sessionmaker[AsyncSession], person_id: int, sealed_key: bytes
) -> AsyncIterator[None]:
    """Marks the person's key when Anthropic refuses it inside, and lets the error go on."""
    try:
        yield
    except anthropic.APIError as error:
        _, key_failure = failure_reason(error)
        if key_failure is not None:
            await mark_key_failure(sessionmaker, person_id, sealed_key, key_failure)
        raise
