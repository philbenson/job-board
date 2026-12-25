"""The model that tailors a resume, on the person's own key.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

from contextlib import AbstractAsyncContextManager

from langchain_core.language_models import BaseChatModel

from job_board.providers.provider import ChatLimits, Effort, Provider

# As a brief's: what the posting asks for is held against each line of the resume, once.
EFFORT: Effort = "medium"
# Thinking counts toward the limit. The longest text a resume may have, all of it kept, is
# some 5,600 tokens of words and 2,700 of the numbers and names around its 150 lines, and
# the rest is room to think: a reply cut off at the limit was paid for and gives nothing.
MAX_TOKENS = 12_000


def reply_seconds(provider: Provider) -> float:
    """The longest one reply is waited for, sized as the interviewer's is.

    12,000 tokens at 25 a second and 30 seconds more make 510 seconds.
    """
    return provider.longest_reply(MAX_TOKENS)


def tailoring_model(
    provider: Provider, key: str, *, base_url: str | None = None
) -> AbstractAsyncContextManager[BaseChatModel]:
    """Opens the provider's model on the person's own key, to be asked for a tailored resume.

    No retries: a retried call costs the person twice, and one that failed is asked for
    again by the person. ``base_url`` is for the tests, which point it at a local server.
    """
    limits = ChatLimits(
        max_tokens=MAX_TOKENS,
        effort=EFFORT,
        timeout_seconds=reply_seconds(provider),
        asked_once=True,
    )
    return provider.opened(key, limits, base_url)
