"""Whether a posting's title is one a person searches for.

A title matches when every word of a searched one is in it as a whole word, in
any order and anywhere, so "Coordinator, Operations" is an operations
coordinator. Level words are ignored, spellings of one word are one word, and a
searched title that belongs to a family searches for the whole family. A
searched title of one word ("Engineer") is broad, and matches only in the part
of a title that names the role or as the word a later part ends with, as in
"Remote - Engineer", never in a team's name. With a level beside it
("Staff Engineer") it is software work, the family it names: to search for, and
to find. A searched internship is one everywhere: it searches for its family's
titles only where they say "intern" too.

A person may type a remark, or several titles as one. Of what they typed, the
text in brackets is left out, and what a slash, a bar, a semicolon or the word
"or" separates is searched for title by title: "Data Analyst (Remote) / Data
Scientist" is two searches. A comma and a dash separate nothing, since "VP,
Engineering" is one title, so "Product Manager, Growth" needs all three words.

The preference, where the two pull apart: a posting wrongly kept costs one
rating, one wrongly left out is a lead never seen, so in doubt it is kept. So
"Product Manager, Implementation" is kept for an implementation manager, and a
person who searches for a narrow title of a family ("Python Back-End Engineer")
is sent all of it.

What this misses: a title that names the work in none of a family's words
("Happiness Hero"), unless the person lists such a title too.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from job_board.searches.role_names import roles_named
from job_board.searches.title_families import FAMILIES
from job_board.searches.title_spelling import (
    LEVELS,
    LEVELS_AT_AN_END,
    spelled,
    without_levels,
)
from job_board.titles import role_part, words

# Fields a person types for the work itself, though no posting's title is read so.
_FIELDS = {
    frozenset({"software", "engineering"}): "software engineer",
    frozenset({"software", "development"}): "software developer",
}

# One never closed runs to the end.
REMARK = re.compile(r"\([^()]*(?:\)|$)|\[[^\[\]]*(?:\]|$)")
_BETWEEN_TITLES = re.compile(r"[/|;]|\bor\b", re.IGNORECASE)


def _titles_in(typed: str) -> list[str]:
    """Each title in what a person typed as one."""
    without_remarks = REMARK.sub(" ", typed)
    parts = _BETWEEN_TITLES.split(without_remarks if words(without_remarks) else typed)
    # "Mid / Senior Data Analyst" is one title: its first part alone would find every "Mid".
    named = [part for part in parts if not set(spelled(part)) <= LEVELS | LEVELS_AT_AN_END]
    return named or parts


def _has_a_level(title: str) -> bool:
    return not (LEVELS | LEVELS_AT_AN_END).isdisjoint(spelled(title))


@dataclass(frozen=True)
class _FamilyWords:
    """A family's titles, as the words to look for."""

    titles: frozenset[frozenset[str]]
    with_a_level: frozenset[frozenset[str]]

    def holds(self, title: str, named: frozenset[str]) -> bool:
        """Whether ``title``, whose words without its level are ``named``, is of this family."""
        return any(member <= named for member in self.titles) or (
            named in self.with_a_level and _has_a_level(title)
        )


_FAMILIES = tuple(
    _FamilyWords(
        frozenset(without_levels(title) for title in family.titles),
        frozenset(frozenset({word}) for word in family.with_a_level),
    )
    for family in FAMILIES
)


@dataclass(frozen=True)
class TitleSearch:
    """Every title a person searches for, as the words a posting's title must hold."""

    searched: frozenset[frozenset[str]]
    # Found only where they are all a title's role says beside its level.
    whole_roles: frozenset[frozenset[str]] = frozenset()

    def finds(self, title: str) -> bool:
        """Whether a posting's title is one of them.

        True, too, when there is no telling: no searched title holds a word, or
        this one does not.
        """
        anywhere = frozenset(spelled(title))
        if not self.searched or not anywhere:
            return True
        alone = roles_named(title).union(spelled(role_part(title)))
        return any(
            searched <= (alone if len(searched) == 1 else anywhere) for searched in self.searched
        ) or (bool(self.whole_roles) and without_levels(role_part(title)) in self.whole_roles)


def title_search(typed: Iterable[str]) -> TitleSearch:
    """The search for the titles a person typed: each one, and the families they belong to."""
    searched: set[frozenset[str]] = set()
    whole_roles: set[frozenset[str]] = set()
    for title in (title for each in typed for title in _titles_in(each)):
        named = without_levels(title)
        if not named:  # nothing but signs: no word to look for
            continue
        work = without_levels(_FIELDS.get(named, title))
        families = [family for family in _FAMILIES if family.holds(title, work)]
        if "intern" in named:
            # Every software job there is would come with the family alone.
            searched.update(member | {"intern"} for family in families for member in family.titles)
            searched.add(named)
            continue
        for family in families:
            searched.update(family.titles)
            whole_roles.update(family.with_a_level)
        # "Staff Engineer" is in its family by that one word, which alone would
        # search for every engineer there is.
        if named not in whole_roles or not _has_a_level(title):
            searched.add(named)
    return TitleSearch(frozenset(searched), frozenset(whole_roles))
