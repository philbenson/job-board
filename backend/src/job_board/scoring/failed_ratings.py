"""What a request that brought no rating says of its posting, and of what it cost.

A failure whose reason is not known here is taken to be no one posting's, and to have
been paid for. No test notices a reason that belongs here and was left out.
"""

from job_board.providers.provider import ReplyFailed

# The reasons that may be one posting's alone, which only the next request tells. A reply
# that cannot be read is no answer either.
UNREADABLE = "unreadable-reply"
UNANSWERED = frozenset({"timed-out", "server-error", UNREADABLE})


def of_the_posting(reason: str) -> bool:
    """Whether ``failure_reason`` read a refusal as neither the key's, its credit's nor its limit's.

    Only of a request that is bad, too large or not to be processed, or of what it
    asked for, which OpenAI says with a 403 (its page on error codes, read on
    2026-12-25) or in a reply that came as a success: any other answer would meet
    every posting.
    """
    return reason.startswith(
        ("refused-400", "refused-413", "refused-422", "refused-403", "refused-200")
    )


def posting_waits(reason: str) -> bool:
    """Whether the posting is left alone for a day, since what it holds may be the fault.

    An error that nobody foresaw, this service's own or the company's client's, stops the
    batch. Its posting would otherwise be first in the next one too, and stop every batch.
    """
    return of_the_posting(reason) or reason in UNANSWERED or reason.startswith("unexpected: ")


# What a request is refused for before the model starts on it, beside a refusal's bare status.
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

    It is then counted nowhere: a run comes every quarter of an hour, and a day of runs
    refused for a limit or a missing model would use up the daily limit with nothing
    rated. What this does not know is counted, since the provider may have billed it. So
    is a reply that began and then failed, whatever reason it is given, and a refusal of
    the posting, whose row makes the posting wait.
    """
    if isinstance(error, ReplyFailed) or of_the_posting(reason):
        return False
    return reason in _REFUSED_UNREAD or reason.startswith(("blocked-", "refused-4"))
