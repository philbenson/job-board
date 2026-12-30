"""Lists of codes that a table's check and the code share, and the check made from one.

Each check is made from its list, so the two never differ. A new code still needs a
migration, and ``tests/test_schema_catalog.py`` fails until there is one. The fetcher
writes the workplaces too, and its own test holds its copy to the table's check.

They stand here, and not with their subjects, because the tables import them, and most
modules about those subjects import the tables.
"""

from collections.abc import Iterable
from typing import Literal, get_args

# As the seal binds it and the table and the routes name it, so a code never changes.
ProviderCode = Literal["anthropic", "openai", "google"]

# Why nothing more is asked on a saved key, as the last request on it found. ``rejected``: the
# key no longer signs in. ``not-permitted``: it can no longer use the model this app asks for
# with its provider. ``no-credit``: its account has run out of credit. Saving a key clears it.
KeyFailure = Literal["rejected", "not-permitted", "no-credit"]

# Why scoring stopped: see ``job_board.model_key.scoring_stop``.
ScoringStop = Literal["spend-limit", "rate-limited", "billing-or-country"]

# Why a run that asks a model stopped short. It is named for the interview, and every run of
# ``job_board.model_runs`` uses it.
InterviewFailure = Literal[
    # The model's provider's answer, read the way scoring reads it, without its details.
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
    # The reply stopped before it was whole, the model declined to give one, or
    # nothing in it could be used.
    "cut-off",
    "declined",
    "empty-reply",
    # The person's key was sealed under another service key, or will not open.
    "not-sealed-here",
    "unopenable",
    # The key was removed, replaced or refused while the run asked on it.
    "key-gone",
    # The service stopped while the run was in flight, or the run could not record how
    # it ended. Its reply may have come, and an interview may have kept it.
    "interrupted",
    # Anything else, logged by its type's name.
    "unexpected",
]
INTERVIEW_FAILURES: tuple[InterviewFailure, ...] = get_args(InterviewFailure)

# What reading a resume's file came to.
type ReadState = Literal["found", "cut", "none_found", "failed"]

# The sources whose jobs a person may add by a link.
Source = Literal["greenhouse", "lever", "ashby"]

# Where the work is done. A plain alias, not a type statement, which would put a
# reference in the schema that the scoring model is given.
Workplace = Literal["remote", "hybrid", "on-site"]

# What a person did about a lead.
MarkKind = Literal["applied", "passed"]

# How an application stands after one of its updates.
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

# What a person's key is used for.
Purpose = Literal["scoring", "interview", "questions", "briefs", "resumes"]
PURPOSES: tuple[Purpose, ...] = get_args(Purpose)

# What a model can write about one lead.
WritingKind = Literal["brief", "resume"]
WRITING_KINDS: tuple[WritingKind, ...] = get_args(WritingKind)

# What dropped a posting: a word on the person's own list, a level below the
# one they want, or a programming language they do not have.
type DropKind = Literal["word", "level", "language"]


def is_one_of(column: str, codes: Iterable[str]) -> str:
    """A check constraint's condition: the column holds one of these codes, or nothing."""
    named = ", ".join(f"'{code}'" for code in codes)
    return f"{column} IN ({named})"
