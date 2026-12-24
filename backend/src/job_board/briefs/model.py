"""The model that writes a brief, on the person's own key.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

from langchain_core.language_models import BaseChatModel

from job_board.providers.provider import ChatLimits, Effort, Provider
from job_board.scoring.model import INPUT_READING_SECONDS, SLOWEST_TOKENS_PER_SECOND

# More than a rating takes: a line of the resume is matched to each thing the posting
# asks for, once for a page that is read before an interview.
EFFORT: Effort = "medium"
# Thinking counts toward the limit. A brief with every list full, each line as long as is
# asked for, is some 4,500 tokens, and the rest is room to think: a reply cut off at the
# limit was paid for and gives nothing. Every token more is time and money for a runaway one.
MAX_TOKENS = 8000
# Sized as the interviewer's is: the whole limit at a speed this model is sure to beat,
# and the time to read the input. 8,000 tokens at 25 a second and 30 seconds more make 350.
REPLY_SECONDS = MAX_TOKENS / SLOWEST_TOKENS_PER_SECOND + INPUT_READING_SECONDS


def brief_model(provider: Provider, key: str, *, base_url: str | None = None) -> BaseChatModel:
    """The provider's model on the person's own key, to be asked for a brief.

    No retries: a retried call costs the person twice, and a brief that failed is
    asked for again by the person. ``base_url`` is for the tests, which point it at
    a local server.
    """
    limits = ChatLimits(max_tokens=MAX_TOKENS, effort=EFFORT, timeout_seconds=REPLY_SECONDS)
    return provider.chat_model(key, limits, base_url)
