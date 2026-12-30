"""The environment variables under which nothing here that asks a model starts: the web
service, the scoring command, the scheduled functions and the evaluation all refuse to.

The rule: a setting is refused if, whatever the code passes, it could send a
person's text or key elsewhere, add a credential or a header to a request, or
write a request to a log or a file. The tests of each provider show that the
others its client reads change nothing.

Left out are the settings that programs of every kind read, such as ``HTTPS_PROXY``
and ``SSL_CERT_FILE``. They are for whoever runs the machine to choose, and on some
networks nothing goes out without them. So a proxy named there can read what is
sent, keys included, if the machine also trusts its certificates.

A setting is logged by its name, never by its value, which may be a credential.
Each provider's module names its own, and all of them are refused, whichever
providers the keys saved are of.
"""

import logging
import os

from job_board.providers.named import PROVIDERS

TRACING_VARIABLES = (
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_TRACING",
    "LANGCHAIN_TRACING",
)
# LangSmith itself takes only the exact text ``true``.
_TRUE = frozenset({"true", "1", "yes"})
# LangChain reads it for every provider: any value but the four below sends each request
# that names no address of its own, with its key, to LangSmith's gateway or to an address
# the value holds. Every model here names its address, and one that forgot to would not
# show it.
GATEWAY_VARIABLE = "LANGSMITH_GATEWAY"
_NO_GATEWAY = frozenset({"", "false", "0", "no"})

log = logging.getLogger(__name__)


class RefusedEnvironment(RuntimeError):
    def __init__(self, names: list[str]) -> None:
        super().__init__(f"refusing to start under {', '.join(names)}; see the log for why")
        self.names = names


def tracing_turned_on() -> str | None:
    for name in TRACING_VARIABLES:
        if os.environ.get(name, "").strip().lower() in _TRUE:
            return name
    return None


def refused_settings() -> list[str]:
    """The names of those that are set, each logged with why it is refused."""
    refused = []
    variable = tracing_turned_on()
    if variable is not None:
        log.error(
            "refusing to start: %s turns on LangSmith tracing, which would send each person's "
            "resume, profile and answers, the postings and the model's replies to LangSmith; "
            "unset it or set it to false",
            variable,
        )
        refused.append(variable)
    if os.environ.get(GATEWAY_VARIABLE, "").lower() not in _NO_GATEWAY:
        log.error(
            "refusing to start: %s could send each person's own key, with their resume, profile "
            "and answers, to LangSmith's gateway or another address; unset it or set it to false",
            GATEWAY_VARIABLE,
        )
        refused.append(GATEWAY_VARIABLE)
    for provider in PROVIDERS.values():
        for setting in provider.refused_settings:
            value = os.environ.get(setting.name)
            if value or (value is not None and setting.refused_when_empty):
                log.error("refusing to start: %s %s", setting.name, setting.why)
                refused.append(setting.name)
    return refused
