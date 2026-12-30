"""The errors that stop a run that asks a model.

Each holds the code that is kept of it. ``LostClaim`` has none, since nothing is recorded then.
Of a reply that was cut off, declined or timed out, nothing else is kept.
"""

from job_board.table_codes import RunFailure


class ReplyCutOff(Exception):
    """The reply reached the token limit, or called tools with nothing that can be read."""

    code: RunFailure = "cut-off"


class ModelDeclined(Exception):
    """The model declined to go on. A request that the provider refuses has the code ``refused``."""

    code: RunFailure = "declined"


class EmptyReply(Exception):
    """The reply held nothing that can be used: no text and no tool call, a set form that
    cannot be read, or one with nothing in it to show.

    The interview does not raise it when the model asked a question beside its tool calls and
    then said nothing of what they gave: it waits for the answer to that question.
    """

    code: RunFailure = "empty-reply"


class ReplyTimedOut(Exception):
    code: RunFailure = "timed-out"


class KeyGone(Exception):
    """The key the run holds is no longer the person's working key: nothing more is sent on it."""

    code: RunFailure = "key-gone"


class LostClaim(Exception):
    """Another run took the interview's claim over when it went stale, or the interview was
    deleted: this run must stop.
    """
