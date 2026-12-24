"""What a reply reports of its tokens, and what the service counted for a person."""

from typing import Any

from canned_anthropic import Reply
from langchain_core.messages.ai import InputTokenDetails, UsageMetadata
from resume_service import run

# Four counts that all differ, so none can stand in another's place unseen.
REPORTED = {
    "input_tokens": 7,
    "cache_read_input_tokens": 1100,
    "cache_creation_input_tokens": 230,
    "output_tokens": 41,
}
KINDS = (7, 1100, 230, 41)  # plain, read from the cache, written to it, written by the model
# The same, as LangChain reports it: the cached ones are inside the input.
METADATA = UsageMetadata(
    input_tokens=1337,
    output_tokens=41,
    total_tokens=1378,
    input_token_details=InputTokenDetails(cache_read=1100, cache_creation=230),
)


def reporting(reply: Reply, usage: dict[str, Any] = REPORTED) -> Reply:
    """The canned reply, saying it came to ``usage``."""
    reply.body["usage"] = usage
    return reply


def of_calls(calls: int) -> tuple[int, ...]:
    """What a row holds after this many replies that each came to ``REPORTED``."""
    return (calls, *(calls * kind for kind in KINDS))


def counted_for(database_url: str, person: int) -> dict[tuple[str, str], tuple[int, ...]]:
    """The person's counts, by purpose and model: the calls, then each kind of token."""
    rows = run(
        database_url,
        "SELECT purpose, model, calls, input_tokens, cache_read_tokens, cache_write_tokens, "
        "output_tokens FROM model_usage WHERE person_id = :person",
        person=person,
    )
    return {(purpose, model): tuple(counts) for purpose, model, *counts in rows}
