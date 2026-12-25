"""The settings of the evaluation command, which no other part of the service reads."""

from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from job_board.providers.anthropic import ANTHROPIC
from job_board.settings import DatabaseSettings, origin

MEASURED = ANTHROPIC  # the provider the command measures, whose key AnthropicSettings reads
LANGSMITH_API = "https://api.smith.langchain.com"
LANGSMITH_ENDPOINT_REFUSAL = (
    "LANGSMITH_ENDPOINT must be the https origin of a LangSmith API, such as "
    "https://eu.api.smith.langchain.com, with no path; http only to 127.0.0.1, ::1 or localhost"
)
# Plain http would send the key in the clear; on this machine it reaches only a
# local server, which the tests run.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _given(value: SecretStr) -> SecretStr:
    # An .env file may list a setting with nothing after the equals sign.
    stripped = value.get_secret_value().strip()
    if not stripped:
        raise ValueError("must not be empty")
    return SecretStr(stripped)


class AnthropicSettings(BaseSettings):
    """What measuring the ratings needs, and all it needs: the owner's own key.

    The key is the one the model calls are paid with. It is never a person's
    saved key, which this command has no way to open.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    anthropic_api_key: SecretStr

    _anthropic_key_given = field_validator("anthropic_api_key")(_given)


class EvaluationSettings(DatabaseSettings, AnthropicSettings):
    """What interviewing the made-up people needs: the database server besides."""


class LangSmithRunSettings(EvaluationSettings):
    """What a run kept in LangSmith needs besides: a LangSmith key, and where its account lives."""

    langsmith_api_key: SecretStr
    langsmith_endpoint: str = LANGSMITH_API

    _langsmith_key_given = field_validator("langsmith_api_key")(_given)

    @field_validator("langsmith_endpoint")
    @classmethod
    def _langsmith_origin(cls, value: str) -> str:
        endpoint = value.strip()
        if not endpoint:
            return LANGSMITH_API
        if origin(endpoint, frozenset({"http", "https"})) is None or (
            urlsplit(endpoint).scheme == "http"
            and urlsplit(endpoint).hostname not in LOOPBACK_HOSTS
        ):
            raise ValueError(LANGSMITH_ENDPOINT_REFUSAL)
        return endpoint.rstrip("/")
