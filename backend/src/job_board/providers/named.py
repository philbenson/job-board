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
# The names as a sentence says that a key of any of them will do.
ANY_NAME = f"{', '.join(_NAMES[:-1])} or {_NAMES[-1]}"


def provider_named(code: str) -> Provider:
    """The provider of that code. The table and the routes hold every code to one named here."""
    return PROVIDERS[code]
