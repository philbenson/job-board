"""The settings under which the web service, the scoring command, the scheduled
functions and the evaluation do not run.

The rule: a setting is refused if, whatever the code passes, it could send a
person's text or key elsewhere, add a credential or a header to a request, or
write a request to a log or a file. The others that a client reads are shown to
change nothing, in the tests of its provider.

It leaves out the settings that programs of every kind read, ``HTTPS_PROXY``,
``ALL_PROXY``, ``SSL_CERT_FILE`` and the like. They say how the whole machine reaches
the internet, which is for whoever runs it to choose, and on some networks nothing
goes out without them. So the providers' clients follow them, and a proxy named
there can read what is sent, keys included, if the machine also trusts its
certificates. The resume store follows no proxy (see ``resumes/store.py``).

LangSmith's are here: a trace would hold each resume, profile, answer and posting
the model reads and every reply it gives, and its gateway stands between a client
and the provider. Each provider's module names those its own client reads, and all
of them are refused, whichever providers the keys saved are of. Each is refused by
name, never by its value, which may be a credential.

LangSmith turns tracing on from any of ``TRACING_VARIABLES``, read as
``TRACING_V2`` first and ``TRACING`` second under either prefix; it takes only
the exact text ``true``, and the refusal takes more, so no spelling slips past.
"""

import logging
import os
from collections.abc import Mapping

from job_board.providers.named import PROVIDERS

TRACING_VARIABLES = (
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_TRACING",
    "LANGCHAIN_TRACING",
)
_TRUE = frozenset({"true", "1", "yes"})
# Read by LangChain for every provider: any value but these four sends each request that
# names no address of its own, with its key, to LangSmith's gateway or to an address the
# value holds. Every model here names its address, and one that forgot to would not show it.
GATEWAY_VARIABLE = "LANGSMITH_GATEWAY"
_NO_GATEWAY = frozenset({"", "false", "0", "no"})

log = logging.getLogger(__name__)


class RefusedEnvironment(RuntimeError):
    """Raised instead of starting under these settings, named in ``names``, by the web
    service and the scheduled functions.
    """

    def __init__(self, names: list[str]) -> None:
        super().__init__(f"refusing to start under {', '.join(names)}; see the log for why")
        self.names = names


def tracing_turned_on(environment: Mapping[str, str] = os.environ) -> str | None:
    """The first variable that turns tracing on, or None when none does."""
    for name in TRACING_VARIABLES:
        if environment.get(name, "").strip().lower() in _TRUE:
            return name
    return None


def refused_settings(environment: Mapping[str, str] = os.environ) -> list[str]:
    """Log each setting refused here, by name, and give their names; empty when none is."""
    refused = []
    variable = tracing_turned_on(environment)
    if variable is not None:
        log.error(
            "refusing to start: %s turns on LangSmith tracing, which would send each person's "
            "resume, profile and answers, the postings and the model's replies to LangSmith; "
            "unset it or set it to false",
            variable,
        )
        refused.append(variable)
    if environment.get(GATEWAY_VARIABLE, "").lower() not in _NO_GATEWAY:
        log.error(
            "refusing to start: %s could send each person's own key, with their resume, profile "
            "and answers, to LangSmith's gateway or another address; unset it or set it to false",
            GATEWAY_VARIABLE,
        )
        refused.append(GATEWAY_VARIABLE)
    for provider in PROVIDERS.values():
        for setting in provider.refused_settings:
            value = environment.get(setting.name)
            if value or (value is not None and setting.refused_when_empty):
                log.error("refusing to start: %s %s", setting.name, setting.why)
                refused.append(setting.name)
    return refused
