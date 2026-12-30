"""What a request that brought no rating says of its posting, and of what it cost.

A failure whose reason is not known here is taken to be no one posting's, and to have
been paid for. No test notices a reason that belongs here and was left out.
"""

from job_board.providers.provider import ReplyFailed

# A reply that the provider's client could not read is no answer. What a batch counts as
# ``unreadable`` is something else: an answer that holds no rating.
UNREADABLE = "unreadable-reply"
# The reasons that may be one posting's alone, which only the next request tells.
UNANSWERED = frozenset({"timed-out", "server-error", UNREADABLE})


def of_the_posting(reason: str) -> bool:
    """Whether the refusal may be of this posting alone; any other would meet every posting.

    It may when the request is bad, too large or not to be processed, or is refused for what it
    asked for. OpenAI says the last with a 403 (its page on error codes, read on 2026-12-25), or
    in a reply that came as a success. ``failure_reason`` gives other names to a refusal of the
    key, of its credit or at a limit.
    """
    return reason.startswith(
        ("refused-400", "refused-413", "refused-422", "refused-403", "refused-200")
    )


def posting_waits(reason: str) -> bool:
    """Whether the posting is left alone for a day, since what it holds may be the fault.

    An error that nobody foresaw stops the batch, and its posting would otherwise be first in
    the next one too, and stop every batch.
    """
    return of_the_posting(reason) or reason in UNANSWERED or reason.startswith("unexpected: ")


# The reasons of a request refused before the model started on it, but for those that are made of
# the answer's status, which ``cost_nothing`` tells by how they begin.
_REFUSED_UNREAD = frozenset(
    {
        "rejected",
        "not-permitted",
        "no-credit",
        "spend-limit",
        "rate-limited",
        "billing-or-country",
        "country-refused",
        "model-not-found",
    }
)


def cost_nothing(error: Exception, reason: str) -> bool:
    """Whether the request was refused before the model started on it, and not for its posting.

    It is then counted nowhere: a run comes every quarter of an hour, so a day of runs
    refused for a limit or a missing model would use up nearly all of the daily limit with
    nothing rated. A reason not known here is counted, since the provider may have billed it. So
    is a reply that began and then failed, whatever reason it is given, and a refusal of
    the posting, whose row makes the posting wait.
    """
    if isinstance(error, ReplyFailed) or of_the_posting(reason):
        return False
    # "blocked-" is from whatever stands in front of the provider, not from the provider.
    return reason in _REFUSED_UNREAD or reason.startswith(("blocked-", "refused-4"))
