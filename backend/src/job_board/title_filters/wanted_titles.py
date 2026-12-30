"""The titles a person asked for, as the check of their own words looks for them.

They are read as the search reads them: the same titles in one entry, and one
spelling for each word. Otherwise the search would find a posting as what the
person asked for, and the check after it drop the same posting.

A person adds a dropped job to their titles by copying it whole, with the team
or the place that follows the role: "Account Executive, Sales". So a title they
want is two things: its role, which must stand side by side in one part of a
posting's title, and its other words, which may stand anywhere in that title.
Neither half would do alone. The role of "VP, Engineering" is every vice
president, and the whole of it is in no one part. The parts are those the
search looks for a role in, since a title may put the team or the place first.

Levels are kept, unlike in the search: someone who wants a senior role may rule
out the word that every such role has.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

from job_board.titles.reading import contains, role_part
from job_board.titles.role_names import parts_through_role, role_of
from job_board.titles.title_spelling import LEVELS, SMALL_WORDS, spelled
from job_board.titles.typed_titles import REMARK, read_typed


@dataclass(frozen=True)
class WantedTitles:
    """What a person asked for: their own words, kept out of every repr."""

    # Each title's role, side by side, and its other words.
    titles: tuple[tuple[tuple[str, ...], frozenset[str]], ...] = field(repr=False)
    # Roles of one word, wanted where a role part ends with one.
    alone: frozenset[str] = field(repr=False)

    def names(self, title: str) -> bool:
        """Whether a posting's title is one of them, whatever else its role says."""
        whole = {*spelled(title)}
        return any(
            self._names_in(spelled(part), whole)
            for part in (role_part(title), *parts_through_role(title))
        )

    def _names_in(self, part: tuple[str, ...], whole: set[str]) -> bool:
        named = [word for word in part if word not in LEVELS]
        return (bool(named) and named[-1] in self.alone) or any(
            contains(part, wanted) and beside <= whole for wanted, beside in self.titles
        )


def _role_and_the_rest(title: str, remarks: str) -> tuple[tuple[str, ...], frozenset[str]]:
    role = spelled(role_of(title))
    # "Engineer (Backend)" is not every engineer, so there a remark counts.
    rest = {*spelled(title), *(spelled(remarks) if len(role) == 1 else ())}
    return role, frozenset(rest - {*role} - SMALL_WORDS)


def wanted_titles(typed: Iterable[str]) -> WantedTitles:
    """What to look for, for everything a person typed as a title."""
    entries = [(read_typed(entry), " ".join(REMARK.findall(entry))) for entry in typed]
    return WantedTitles(
        tuple(
            _role_and_the_rest(title, remarks)
            for entry, remarks in entries
            for title in entry.titles
        ),
        frozenset[str]().union(*(entry.alone for entry, _ in entries)),
    )
