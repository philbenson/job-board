"""The LangSmith client of one run: every trace goes whole to the address the settings name.

LangSmith's library reads variables of its own from the environment, which may be
set for another project. Those it lets an argument overrule change nothing here;
a run refuses to start under the others that would send a trace, or part of one,
anywhere else. The workspace is refused though an argument overrules it, to tell
whoever chose one that the run would not go there. The list was read from langsmith
0.14.17. A proxy that the whole machine is given is still followed.

The service has no such list: it refuses tracing itself, so it sends no trace for
these to redirect.
"""

import logging
import os
import re
from collections.abc import Callable, Mapping
from typing import Any

from langsmith import Client

from job_board.evaluation.settings import LangSmithRunSettings

_PREFIXES = ("LANGSMITH_", "LANGCHAIN_")  # the library reads each name under both
_SENT_ELSEWHERE = {
    "RUNS_ENDPOINTS": "sends every trace to the addresses it holds, not to LANGSMITH_ENDPOINT",
    "WORKSPACE_ID": "names a workspace, and a run is kept in the key's own",
    "FAILED_TRACES_DIR": "keeps in files the traces that LangSmith does not take",
    "TEST_CACHE": "keeps in files what LangSmith is sent",
}
_FOLDER_IN_TRACEBACK = re.compile(r'\bFile "[^"\n]*[/\\]')

log = logging.getLogger(__name__)


def refused_langsmith_settings(environment: Mapping[str, str] = os.environ) -> list[str]:
    """Log each setting refused here, by name, and give their names; empty when none is."""
    refused = []
    for name, why in _SENT_ELSEWHERE.items():
        for variable in (prefix + name for prefix in _PREFIXES):
            if environment.get(variable):
                log.error("refusing to start: %s %s; unset it", variable, why)
                refused.append(variable)
    return refused


def _without_folders(part: dict[str, Any]) -> dict[str, Any]:
    """Takes the folders of this computer, and so its user's name, out of a traceback.

    The library passes each run's inputs, outputs and metadata here too, and its
    error as ``{"error": <text>}``. A path in an error's own message stays.
    """
    error = part.get("error")
    if not isinstance(error, str):
        return part
    return {**part, "error": _FOLDER_IN_TRACEBACK.sub('File "', error)}


def langsmith_client(
    settings: LangSmithRunSettings, refused: Callable[[Exception], None]
) -> Client:
    """A client to close after the run; ``refused`` gets each error of a trace not taken.

    It is called from the client's own threads, and before a flush returns.
    """
    return Client(
        api_url=settings.langsmith_endpoint,
        api_key=settings.langsmith_api_key.get_secret_value(),
        workspace_id="",  # left out, a profile saved on this computer can name one
        tracing_mode="langsmith",  # left out, a variable can choose a telemetry collector
        tracing_error_callback=refused,
        # Left out, each is read from the environment. The client then drops traces or
        # their words before it sends them, with nothing to call back about. The people
        # are invented, so nothing needs hiding.
        tracing_sampling_rate=1.0,
        hide_inputs=False,
        hide_outputs=False,
        hide_metadata=False,
        anonymizer=_without_folders,
        # Else each run holds the value of every LANGSMITH_ and LANGCHAIN_ variable whose
        # name does not look like a secret's, such as headers that carry a credential.
        omit_traced_runtime_info=True,
    )
