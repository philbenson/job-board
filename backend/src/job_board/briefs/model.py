"""The model that writes a brief, on the person's own key.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

from contextlib import AbstractAsyncContextManager

from langchain_core.language_models import BaseChatModel

from job_board.providers.provider import ChatLimits, Effort, Provider

# More than a rating takes: a line of the resume is matched to each thing the posting
# asks for, once for a page that is read before an interview.
EFFORT: Effort = "medium"
# Thinking counts toward the limit. A brief with every list full, each line as long as is
# asked for, is some 4,500 tokens, and the rest is room to think: a reply cut off at the
# limit was paid for and gives nothing. Every token more is time and money for a runaway one.
MAX_TOKENS = 8000


def reply_seconds(provider: Provider) -> float:
    """The longest one reply is waited for, sized as the interviewer's is.

    8,000 tokens at 25 a second and 30 seconds more make 350 seconds.
    """
    return provider.longest_reply(MAX_TOKENS)


def brief_model(
    provider: Provider, key: str, *, base_url: str | None = None
) -> AbstractAsyncContextManager[BaseChatModel]:
    """Opens the provider's model on the person's own key, to be asked for a brief.

    No retries: a retried call costs the person twice, and a brief that failed is
    asked for again by the person. ``base_url`` is for the tests, which point it at
    a local server.
    """
    limits = ChatLimits(
        max_tokens=MAX_TOKENS,
        effort=EFFORT,
        timeout_seconds=reply_seconds(provider),
        asked_once=True,
    )
    return provider.opened(key, limits, base_url)
