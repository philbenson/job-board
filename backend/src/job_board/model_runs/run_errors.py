"""The errors that stop a run that asks a model.

Each holds the code that is kept of it. ``LostClaim`` has none, since nothing is recorded then.
"""

from job_board.table_codes import RunFailure


class ReplyCutOff(Exception):
    """The reply reached the token limit, or called tools with nothing that can be read."""

    code: RunFailure = "cut-off"


class ModelDeclined(Exception):
    """The model declined to go on. The code ``refused`` is the provider's, of the request."""

    code: RunFailure = "declined"


class EmptyReply(Exception):
    """The reply held nothing that can be used: no text and no tool call, a set form that
    cannot be read, or one with nothing in it to show.

    The interview does not raise it for an empty reply after tool calls whose reply asked a
    question: it waits on that question instead.
    """

    code: RunFailure = "empty-reply"


class ReplyTimedOut(Exception):
    code: RunFailure = "timed-out"


class KeyGone(Exception):
    """The key the run holds is no longer the person's working key."""

    code: RunFailure = "key-gone"


class LostClaim(Exception):
    """Another run took the interview's claim over when it went stale, or the interview was
    deleted: this run must stop.
    """
