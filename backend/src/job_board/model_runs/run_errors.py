"""The errors that stop a run that asks a model.

Each holds the code that is kept of it. ``LostClaim`` has none, since nothing is recorded then.
"""

from job_board.table_codes import InterviewFailure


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
