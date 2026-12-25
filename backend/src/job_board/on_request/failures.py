"""Why a run that asks a model stopped short, as one list the tables and the answers share.

Named for the interview, and used by every run of ``job_board.on_request`` as
well.
"""

from typing import Literal, get_args

InterviewFailure = Literal[
    # The model's provider's answer, read the way scoring reads it, without its details.
    "timed-out",
    "connection-error",
    "rejected",
    "not-permitted",
    "model-not-found",
    # The provider does not serve the country this service asks from, or it could be that
    # and could be that the key's account has no billing.
    "country-refused",
    "billing-or-country",
    "no-credit",  # or at a spending limit, their own or their tier's: see ``run_failures``
    "rate-limited",
    "server-error",
    "refused",
    # The reply stopped before it was whole, the model declined to give one, or
    # nothing in it could be used.
    "cut-off",
    "declined",
    "empty-reply",
    # The person's key was sealed under another service key, or will not open.
    "not-sealed-here",
    "unopenable",
    # The key was removed, replaced or refused while the run asked on it.
    "key-gone",
    # The service stopped while the run was in flight, or the run could not record how
    # it ended. Its reply may have come, and an interview may have kept it.
    "interrupted",
    # Anything else, logged by its type's name.
    "unexpected",
]
INTERVIEW_FAILURES: tuple[InterviewFailure, ...] = get_args(InterviewFailure)


def failure_is_known(column: str) -> str:
    """The check constraint's condition: the column holds one of the codes or nothing."""
    codes = ", ".join(f"'{code}'" for code in INTERVIEW_FAILURES)
    return f"{column} IN ({codes})"


class ReplyCutOff(Exception):
    """The model's reply stopped before it was whole; nothing of it is kept.

    It reached the token limit, or it called tools with nothing that can be read.
    """

    code: InterviewFailure = "cut-off"


class ModelDeclined(Exception):
    """The model stopped its reply by declining to go on; nothing of it is kept.

    Not ``refused``, which is the provider refusing the request itself.
    """

    code: InterviewFailure = "declined"


class EmptyReply(Exception):
    """The model's reply came to nothing that can be used: no text and no tool
    call, a set form that cannot be read, or one with nothing in it to show.
    Nothing of it is kept.

    Not raised by the interview for such a reply after tool calls whose reply
    asked a question: it waits on that question instead.
    """

    code: InterviewFailure = "empty-reply"


class ReplyTimedOut(Exception):
    """The model's reply was not whole within the time one is given; nothing of it is kept."""

    code: InterviewFailure = "timed-out"


class KeyGone(Exception):
    """The key the run holds is no longer the person's working key, so it asks no more on it."""

    code: InterviewFailure = "key-gone"


class LostClaim(Exception):
    """This run no longer holds the interview, so it must stop.

    Another run took the claim over when it went stale, or the interview was
    deleted. It records no failure: the interview is the other run's, or gone.
    """
