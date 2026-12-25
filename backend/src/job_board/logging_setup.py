"""Where the service's own log lines go, and what uvicorn's say of an address.

Uvicorn configures only its own loggers, so without this the ``job_board``
loggers fall through to Python's last-resort handler, which prints warnings and
above: a refused sign-in's reason, logged at info, would reach no one.

Uvicorn's access log writes each request's address, and its lines here leave out
the query. Under a development instance of Clerk, a sign-in that left the page
comes back with a credential there, ``__clerk_db_jwt``, which Clerk's own pages
warn can be read in a server's log (read on 2026-12-25).
"""

import logging
import sys

LOGGER_NAME = "job_board"
HANDLER_NAME = "job_board.stderr"
ACCESS_LOGGER_NAME = "uvicorn.access"
LINE_FORMAT = "%(levelname)s:     %(name)s: %(message)s"  # aligned with uvicorn's own lines


class _StandardError(logging.Handler):
    """Writes to whatever ``sys.stderr`` is when a line is written, not when built."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            sys.stderr.write(self.format(record) + "\n")
            sys.stderr.flush()
        except Exception:
            self.handleError(record)


def _without_query(record: logging.LogRecord) -> bool:
    match record.args:
        case (client, method, str(address), *rest):  # as uvicorn's AccessFormatter reads them
            record.args = (client, method, address.partition("?")[0], *rest)
    return True


def configure_logging() -> None:
    """Send the service's info lines and above to standard error, adding the handler once,
    and trim the lines of uvicorn's access log.
    """
    logging.getLogger(ACCESS_LOGGER_NAME).addFilter(_without_query)  # a second time adds nothing
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if any(handler.get_name() == HANDLER_NAME for handler in logger.handlers):
        return
    handler = _StandardError()
    handler.set_name(HANDLER_NAME)
    handler.setFormatter(logging.Formatter(LINE_FORMAT))
    logger.addHandler(handler)
