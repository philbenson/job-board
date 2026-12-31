"""Lists of codes that a table's check and the code share, and the check made from one.

A new code needs a migration, and ``tests/test_schema_catalog.py`` fails until there is
one. The fetcher writes the workplaces too, and its own test holds its copy to the
table's check.

The lists stand here, and not with their subjects, because the tables import them, and
most modules about those subjects import the tables.
"""

from collections.abc import Iterable
from typing import Literal, get_args

# A code never changes: the seal of each saved key is bound to it.
ProviderCode = Literal["anthropic", "openai", "google"]

# Why nothing more is asked on a saved key until one is saved again. ``not-permitted``: it can
# no longer use the model this app asks for with its provider.
KeyFailure = Literal["rejected", "not-permitted", "no-credit"]

# Why scoring stopped: see ``job_board.model_key.scoring_stop``.
ScoringStop = Literal["spend-limit", "rate-limited", "billing-or-country"]

# Why a run of ``job_board.model_runs`` stopped short.
RunFailure = Literal[
    "timed-out",
    "connection-error",
    "rejected",
    "not-permitted",
    "model-not-found",
    # The provider does not serve the country this service asks from, or it could be that
    # and could be that the key's account has no billing.
    "country-refused",
    "billing-or-country",
    # Or at a spending limit, their own or their tier's: ``job_board.model_runs.reading_failures``.
    "no-credit",
    "rate-limited",
    "server-error",
    "refused",
    "cut-off",
    "declined",
    "empty-reply",
    "not-sealed-here",  # the person's key was sealed under another service key
    "unopenable",
    # The key was removed, replaced or refused while the run asked on it.
    "key-gone",
    # The service stopped while the run was in flight, or the run could not record how
    # it ended. Its reply may have come, and an interview may have kept it.
    "interrupted",
    "unexpected",
]
RUN_FAILURES: tuple[RunFailure, ...] = get_args(RunFailure)

type ReadState = Literal["found", "cut", "none_found", "failed"]

# The sources whose jobs a person may add by a link.
LinkSource = Literal["greenhouse", "lever", "ashby"]

# The source of a posting that belongs to one person, who added it. The fetcher has none of
# this name, and neither the settings nor a link can name its board.
OWN = "own"

# Where the work is done. A plain alias, not a type statement, which would put a
# reference in the schema that the scoring model is given.
Workplace = Literal["remote", "hybrid", "on-site"]

MarkKind = Literal["applied", "passed"]

Stage = Literal[
    "heard-back",
    "recruiter-screen",
    "interview",
    "final-round",
    "offer",
    "rejected",
    "withdrew",
    "no-response",
]

Purpose = Literal["scoring", "interview", "questions", "briefs", "resumes"]
PURPOSES: tuple[Purpose, ...] = get_args(Purpose)

WritingKind = Literal["brief", "resume"]
WRITING_KINDS: tuple[WritingKind, ...] = get_args(WritingKind)

# What a document is that a person keeps beside a job, in the order that they are shown in.
DocumentKind = Literal["resume", "cover-letter", "interview-guide", "notes", "briefing"]
DOCUMENT_KINDS: tuple[DocumentKind, ...] = get_args(DocumentKind)

# What dropped a posting: a word on the person's own list, a level below the
# one they want, or a programming language they do not have.
type DropKind = Literal["word", "level", "language"]


def is_one_of(column: str, codes: Iterable[str]) -> str:
    """A check constraint's condition: the column holds one of these codes, or nothing."""
    named = ", ".join(f"'{code}'" for code in codes)
    return f"{column} IN ({named})"
