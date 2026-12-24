"""The model the interviewer talks through, on the person's own key.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

from collections.abc import Callable

from langchain_core.language_models import BaseChatModel

from job_board.providers.provider import ChatLimits, Effort, Provider
from job_board.scoring.model import INPUT_READING_SECONDS, SLOWEST_TOKENS_PER_SECOND

# Each turn reads a resume and a conversation and picks the next question or a
# section to save: more judgement than a rating's, still paid for from the
# person's own key at every answer.
EFFORT: Effort = "medium"
# Thinking counts toward the limit: this leaves room for thinking at that
# effort, a question and a section's whole save in one reply, and still bounds
# what a runaway reply costs.
MAX_TOKENS = 8192
# Sized, as scoring's is, to let the whole token limit arrive at a speed this
# model is sure to beat, plus the time to read the input: 8,192 tokens at 25 a
# second and 30 seconds more make about 358 seconds. A reply that times out
# fails the run, and the person retries it.
TIMEOUT_SECONDS = MAX_TOKENS / SLOWEST_TOKENS_PER_SECOND + INPUT_READING_SECONDS

# Builds the chat model for one run from the person's key. Only the tests give one: None
# in its place asks for the real model, ``interview_model``.
type InterviewModelFactory = Callable[[str], BaseChatModel]


def interview_model(provider: Provider, key: str, *, base_url: str | None = None) -> BaseChatModel:
    """The provider's model on the person's own key, to be shown the interviewer's tools.

    No retries: a retried call costs the person twice, and a failed run is
    retried by the person, from its last saved step. ``base_url`` is for the
    tests, which point it at a local server.
    """
    limits = ChatLimits(max_tokens=MAX_TOKENS, effort=EFFORT, timeout_seconds=TIMEOUT_SECONDS)
    return provider.chat_model(key, limits, base_url)
