"""What both functions do before their work, and how either one fails.

Invariant: Lambda writes a failed run's error to the log, so every error that
leaves a handler says only what this package put in it: a setting's or a
parameter's name, a person's id, a kind of failure. A library's own error text
can name the database's server and user or quote a request.
"""

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

from job_board.environment_refusal import RefusedEnvironment, refused_settings
from job_board.logging_setup import LOGGER_NAME


class RunFailed(Exception):
    """The run failed, and Lambda must count it as failed."""


def start() -> None:
    """Set the log's levels, then refuse an environment that could carry a person's text out.

    Lambda's own handler, on the root logger, writes the lines, so none is
    added here: a second would write each line twice. Libraries stay at
    warnings, since at debug the AWS library logs whole answers, the database's
    address among them.
    """
    logging.getLogger().setLevel(logging.WARNING)
    logging.getLogger(LOGGER_NAME).setLevel(logging.INFO)
    refused = refused_settings()
    if refused:
        raise RefusedEnvironment(refused)


def setting(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RunFailed(f"{name} is required")
    return value


@contextmanager
def failing_by_kind() -> Iterator[None]:
    """Let an error nobody foresaw fail the run by its type alone, its traceback kept."""
    try:
        yield
    except RunFailed, RefusedEnvironment:
        raise
    except Exception as error:
        failure = RunFailed(f"unexpected: {type(error).__name__}")
        raise failure.with_traceback(error.__traceback__) from None
