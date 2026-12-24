"""The model that answers a question, on the person's own key.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from langchain_core.language_models import BaseChatModel

from job_board.providers.provider import ChatLimits, Effort, Provider

# Picking what to read and saying what it says is a rating's worth of judgement, and
# a question may take MODEL_CALLS (job_board.questions.limits) of these.
EFFORT: Effort = "low"
# Thinking counts toward the limit. An answer of 200 words is about 300 tokens, and
# the rest is room to weigh twenty-five leads; every token more is time and money a
# runaway reply may take, MODEL_CALLS times over.
MAX_TOKENS = 3000

# Opens the chat model for one run on the person's key. Only the tests give one: None
# in its place asks for the real model, ``question_model``.
type QuestionModelFactory = Callable[[str], AbstractAsyncContextManager[BaseChatModel]]


def reply_seconds(provider: Provider) -> float:
    """The longest one reply is waited for, sized as the interviewer's is.

    3,000 tokens at 25 a second and 30 seconds more make 150 seconds.
    """
    return provider.longest_reply(MAX_TOKENS)


def question_model(
    provider: Provider, key: str, *, base_url: str | None = None
) -> AbstractAsyncContextManager[BaseChatModel]:
    """Opens the provider's model on the person's own key, to be shown the question's tools.

    No retries: a retried call costs the person twice, and a question that failed
    is asked again by the person. ``base_url`` is for the tests, which point it at
    a local server.
    """
    limits = ChatLimits(
        max_tokens=MAX_TOKENS, effort=EFFORT, timeout_seconds=reply_seconds(provider)
    )
    return provider.opened(key, limits, base_url)
