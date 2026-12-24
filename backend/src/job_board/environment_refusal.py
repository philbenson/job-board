"""The settings under which neither the web service nor the scoring command runs.

Each one could carry a person's text out: a LangSmith trace would hold each
resume, profile, answer and posting the model reads and every reply it gives.
LangSmith's are here; each provider's module names those its own client reads,
and all of them are refused, whichever providers the keys saved are of. Each is
refused by name, never by its value, which may be a credential.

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

log = logging.getLogger(__name__)


class RefusedEnvironment(RuntimeError):
    """The web service will not start under these settings, named in ``names``."""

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
    for provider in PROVIDERS.values():
        for setting in provider.refused_settings:
            value = environment.get(setting.name)
            if value or (value is not None and setting.refused_when_empty):
                log.error("refusing to start: %s %s", setting.name, setting.why)
                refused.append(setting.name)
    return refused
