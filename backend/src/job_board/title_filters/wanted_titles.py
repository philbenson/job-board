"""The titles a person asked for, as the check of their own words looks for them.

A person adds a dropped job to their titles by copying it whole, with the team
or the place that follows the role: "Account Executive, Sales". So a title they
want is two things: its role, which must stand side by side in the role part of
a posting's title, and its other words, which may stand anywhere in that title.

Neither half would do alone. The role of "VP, Engineering" is every vice
president, and the whole of it is in no role part.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

from job_board.searches.title_matching import REMARK
from job_board.searches.title_spelling import SMALL_WORDS
from job_board.titles import contains, role_part, words

_SHORTENED = {"sr": "senior", "jr": "junior"}


def _in_full(title: str) -> tuple[str, ...]:
    """The title's words with a shortened level written out."""
    return tuple(_SHORTENED.get(word, word) for word in words(title))


@dataclass(frozen=True)
class WantedTitle:
    """One title a person asked for."""

    # Their own words, kept out of every repr and so out of every traceback.
    role: tuple[str, ...] = field(repr=False)
    beside: frozenset[str] = field(repr=False)  # its other words


def _wanted(typed: str) -> WantedTitle:
    role = _in_full(role_part(typed))
    beside = {*_in_full(REMARK.sub(" ", typed))}
    if len(role) == 1:
        # "Engineer (Backend)" is not every engineer, so here a remark counts.
        beside.update(_in_full(typed))
    return WantedTitle(role, frozenset(beside - {*role} - SMALL_WORDS))


def wanted_titles(typed: Iterable[str]) -> tuple[WantedTitle, ...]:
    """What to look for, for each title a person typed."""
    return tuple(_wanted(title) for title in typed)


def names_one_of(title: str, wanted: tuple[WantedTitle, ...]) -> bool:
    """Whether a posting's title is one a person asked for, whatever else its role says."""
    role, whole = _in_full(role_part(title)), {*_in_full(title)}
    return any(contains(role, each.role) and each.beside <= whole for each in wanted)
