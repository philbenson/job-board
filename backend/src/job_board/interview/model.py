"""The model the interviewer talks through, on the person's own key.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from langchain_core.language_models import BaseChatModel

from job_board.providers.provider import ChatLimits, Effort, Provider

# Each turn reads a resume and a conversation and picks the next question or a
# section to save: more judgement than a rating's, still paid for from the
# person's own key at every answer.
EFFORT: Effort = "medium"
# Thinking counts toward the limit: this leaves room for thinking at that
# effort, a question and a section's whole save in one reply, and still bounds
# what a runaway reply costs.
MAX_TOKENS = 8192

# Opens the chat model for one run on the person's key. Only the tests give one: None
# in its place asks for the real model, ``interview_model``.
type InterviewModelFactory = Callable[[str], AbstractAsyncContextManager[BaseChatModel]]


def reply_seconds(provider: Provider) -> float:
    """The longest one reply is waited for, sized as scoring's is.

    8,192 tokens at 25 a second and 30 seconds more make about 358 seconds. A
    reply that times out fails the run, and the person retries it.
    """
    return provider.longest_reply(MAX_TOKENS)


def interview_model(
    provider: Provider, key: str, *, base_url: str | None = None
) -> AbstractAsyncContextManager[BaseChatModel]:
    """Opens the provider's model on the person's own key, to be shown the interviewer's tools.

    No retries: a retried call costs the person twice, and a failed run is
    retried by the person, from its last saved step. ``base_url`` is for the
    tests, which point it at a local server.
    """
    limits = ChatLimits(
        max_tokens=MAX_TOKENS, effort=EFFORT, timeout_seconds=reply_seconds(provider)
    )
    return provider.opened(key, limits, base_url)
