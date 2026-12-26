"""Lists of codes that a table's check and the code share, and the check made from one.

Each check is made from its list, so the two never differ. A new code still needs a
migration, and ``tests/test_schema_catalog.py`` fails until there is one. The fetcher
writes the workplaces too, and its own test holds its copy to the table's check.

A list stands here when the module that is about it loads the tables or a model's
client, which the tables cannot load in turn. The others stand with their subject.
"""

from collections.abc import Iterable
from typing import Literal

# As the seal binds it and the table and the routes name it, so a code never changes.
ProviderCode = Literal["anthropic", "openai", "google"]

# Why scoring stopped: see ``job_board.model_key.scoring_stop``.
ScoringStop = Literal["spend-limit", "rate-limited", "billing-or-country"]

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

# What dropped a posting: a word on the person's own list, a level below the
# one they want, or a programming language they do not have.
type DropKind = Literal["word", "level", "language"]


def is_one_of(column: str, codes: Iterable[str]) -> str:
    """A check constraint's condition: the column holds one of these codes, or nothing."""
    named = ", ".join(f"'{code}'" for code in codes)
    return f"{column} IN ({named})"
