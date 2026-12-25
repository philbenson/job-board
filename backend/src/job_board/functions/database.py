"""The database as a function reaches it: over the internet, for one run.

Invariants:

- Only an address that demands encryption is used. Every weaker mode may send
  the password and the data in plain text.
- An engine lives for one run. Each run has an event loop of its own, and a
  pooled connection belongs to the loop it was opened under: the next run
  would be handed one whose loop has closed.
- A refusal names the parameter the address came from, never the address.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.database import make_engine
from job_board.functions.start import RunFailed

ENCRYPTED_MODES = frozenset({"require", "verify-ca", "verify-full"})
# The database's server first asks after a client that has been silent for 30
# seconds, then asks every 10, and ends its session once three questions have had
# no answer. A function stopped at its limit, or an environment AWS freezes or
# discards, may never close its connection, and the default, the operating
# system's, is two hours on Linux: until the session ends it holds the person's
# lock, and their next batch finds it held.
KEEPALIVES = "-c tcp_keepalives_idle=30 -c tcp_keepalives_interval=10 -c tcp_keepalives_count=3"
# A proxy in front of the server may answer those questions itself for a function
# that has gone, so the server also ends a session that has asked for nothing for
# 900 seconds: longer than any one rating, and as long as a function may run. That
# limit does not count for a session inside a transaction, which has one of its own,
# of 60 seconds. It can be short because no transaction here waits for a model or for
# the queue. The longest silence inside one is the search over the open postings, which
# runs in Python while a batch is picked and takes some seconds at ten thousand of
# them. Both limits are in milliseconds.
SILENCE = "-c idle_session_timeout=900000 -c idle_in_transaction_session_timeout=60000"


def encrypted(address: str, parameter: str) -> URL:
    """The address, in SQLAlchemy's form, with those settings added; or a refusal."""
    url = make_url(address)
    # An address that gives the mode twice arrives as a tuple, and is refused:
    # drivers differ on which of two they follow.
    if url.query.get("sslmode") not in ENCRYPTED_MODES:
        raise RunFailed(
            f"the database address in the parameter {parameter} must demand encryption: "
            "end it with sslmode=require, verify-ca or verify-full, once"
        )
    given = url.query.get("options", ())
    options = [given] if isinstance(given, str) else [*given]
    return url.update_query_dict({"options": " ".join([*options, KEEPALIVES, SILENCE])})


@asynccontextmanager
async def one_runs_engine(url: URL) -> AsyncIterator[AsyncEngine]:
    """An engine for this run and its event loop, every connection closed on leaving."""
    engine = make_engine(url)
    try:
        yield engine
    finally:
        await engine.dispose()
