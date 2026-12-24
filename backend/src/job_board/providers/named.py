"""The provider for the code a saved key's row, a seal or a request names it by."""

from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.google import GOOGLE
from job_board.providers.openai import OPENAI
from job_board.providers.provider import Provider

PROVIDERS: dict[str, Provider] = {provider.code: provider for provider in (ANTHROPIC,)}
# With those whose keys are not taken yet, for the settings refused of each.
WRITTEN = (*PROVIDERS.values(), OPENAI, GOOGLE)
# The names as a sentence says that a key of any of them will do.
ANY_NAME = " or ".join(provider.name for provider in PROVIDERS.values())


def provider_named(code: str) -> Provider:
    """The provider of that code. The table and the routes hold every code to one named here."""
    return PROVIDERS[code]
