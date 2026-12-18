"""Whether a posting's title is one a person searches for.

A title matches when every word of a searched one is in it as a whole word, in
any order and anywhere, so "Coordinator, Operations" is an operations
coordinator. Level words are ignored, spellings of one word are one word, and a
searched title that belongs to a family searches for the whole family. A
searched title of one word ("Engineer") is broad, and matches only in the part
of a title that names the role, never in a team's name.

The preference, where the two pull apart: a posting wrongly kept costs one
rating, one wrongly left out is a lead never seen, so in doubt it is kept. So
"Product Manager, Implementation" is kept for an implementation manager, and a
person who searches for a narrow title of a family ("Python Back-End Engineer")
is sent all of it.

What this misses: a title that names the work in none of a family's words
("Happiness Hero"), or leaves the kind of work out ("Senior Engineer,
Payments" for a software engineer), unless the person lists such a title too.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from job_board.searches.title_families import FAMILIES
from job_board.titles import role_part, words

# Spellings of one word. The two-word ones are read before the single words.
_PAIRS = {
    ("back", "end"): "backend",
    ("front", "end"): "frontend",
    ("full", "stack"): "fullstack",
    ("on", "boarding"): "onboarding",
    ("entry", "level"): "entry-level",
    ("mid", "level"): "mid-level",
}
_SPELLINGS = {
    "back-end": "backend",
    "front-end": "frontend",
    "full-stack": "fullstack",
    "on-boarding": "onboarding",
    "co-ordinator": "coordinator",
    "ops": "operations",
    "mgr": "manager",
    "sr": "senior",
    "jr": "junior",
    "engineers": "engineer",
    "developers": "developer",
    "managers": "manager",
    "coordinators": "coordinator",
    "specialists": "specialist",
    "implementations": "implementation",
}

# Words that only ever say how senior a role is.
_LEVELS = frozenset(
    {
        *("senior", "junior", "mid", "mid-level", "midlevel", "entry-level", "intermediate"),
        *("i", "ii", "iii", "iv", "v", "1", "2", "3", "4", "5", "l1", "l2", "l3", "l4", "l5"),
    }
)
# Words that say it only in front of a role or after it: "Associate Account
# Manager" has a level, "Operations Associate" and "Chief of Staff" have none.
_LEVELS_AT_AN_END = frozenset({"staff", "principal", "lead", "associate", "distinguished"})
_SMALL_WORDS = frozenset({"a", "an", "and", "at", "for", "in", "of", "the", "to", "with"})


def _spelled(title: str) -> tuple[str, ...]:
    """The title's words with each spelling of one word made the same."""
    found: list[str] = []
    for word in words(title):
        if found and (joined := _PAIRS.get((found[-1], word))):
            found[-1] = joined
        else:
            found.append(_SPELLINGS.get(word, word))
    return tuple(found)


def _without_levels(title: str) -> frozenset[str]:
    """The words that name the work; those of the level only when there are no others."""
    role, whole = _spelled(role_part(title)), _spelled(title)
    beside = whole[len(role) :]
    if whole[: len(role)] == role and set(beside) <= _LEVELS | _LEVELS_AT_AN_END:
        whole = role  # "Software Engineer, Staff"
    named = [word for word in whole if word not in _LEVELS | _SMALL_WORDS]
    while len(named) > 1 and named[0] in _LEVELS_AT_AN_END:
        named.pop(0)
    return frozenset(named or whole)


_FAMILIES = tuple(tuple(_without_levels(title) for title in family.titles) for family in FAMILIES)


@dataclass(frozen=True)
class TitleSearch:
    """Every title a person searches for, as the words a posting's title must hold."""

    searched: frozenset[frozenset[str]]

    def finds(self, title: str) -> bool:
        """Whether a posting's title is one of them.

        True, too, when there is no telling: no searched title holds a word, or
        this one does not.
        """
        anywhere, in_the_role = frozenset(_spelled(title)), frozenset(_spelled(role_part(title)))
        if not self.searched or not anywhere:
            return True
        return any(
            searched <= (in_the_role if len(searched) == 1 else anywhere)
            for searched in self.searched
        )


def title_search(titles: Iterable[str]) -> TitleSearch:
    """The search for these titles: each one, and the families they belong to."""
    searched: set[frozenset[str]] = set()
    for title in titles:
        named = _without_levels(title)
        if not named:  # nothing but signs: no word to look for
            continue
        searched.add(named)
        for family in _FAMILIES:
            if any(member <= named for member in family):
                searched.update(family)
    return TitleSearch(frozenset(searched))
