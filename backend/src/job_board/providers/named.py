"""The provider for the code a saved key's row, a seal or a request names it by."""

from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.google import GOOGLE
from job_board.providers.openai import OPENAI
from job_board.providers.provider import Provider

# In the order a person is shown them.
PROVIDERS: dict[str, Provider] = {
    provider.code: provider for provider in (ANTHROPIC, OPENAI, GOOGLE)
}
_NAMES = [provider.name for provider in PROVIDERS.values()]
ANY_NAME = f"{', '.join(_NAMES[:-1])} or {_NAMES[-1]}"


def provider_named(code: str) -> Provider:
    """The routes take no other code, and every query that picks a key leaves out one that
    this build does not know (``of_known_provider`` in ``job_board/model_key/saved_key.py``).
    """
    return PROVIDERS[code]
