"""Whether a posting's title is one a person searches for.

A title matches when every word of a searched one is in it as a whole word, in
any order and anywhere, so "Coordinator, Operations" is an operations
coordinator. Level words are ignored, spellings of one word are one word, and a
searched title that belongs to a family searches for the whole family. A
searched title of one word ("Engineer") is broad, and matches only in the part
of a title that names the role, never in a team's name. With a level beside it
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

from job_board.searches.title_families import FAMILIES
from job_board.titles import role_part, words

# Spellings of one thing. Those of several words are read before the single words.
_PAIRS = {
    ("back", "end"): "backend",
    ("front", "end"): "frontend",
    ("full", "stack"): "fullstack",
    ("on", "boarding"): "onboarding",
    ("entry", "level"): "entry-level",
    ("mid", "level"): "mid-level",
    ("go", "to"): "go-to",  # with the next, so that it names no language
    ("go-to", "market"): "go-to-market",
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
    "vp": "vice president",
    "hr": "human resources",
    "ae": "account executive",
    "swe": "software engineer",
    "sre": "site reliability engineer",
    "golang": "go",
    "internship": "intern",
    "internships": "intern",
    "interns": "intern",
    "administrators": "administrator",
    "analysts": "analyst",
    "assistants": "assistant",
    "associates": "associate",
    "consultants": "consultant",
    "coordinators": "coordinator",
    "developers": "developer",
    "engineers": "engineer",
    "leads": "lead",
    "managers": "manager",
    "members": "member",
    "partners": "partner",
    "representatives": "representative",
    "specialists": "specialist",
    "implementations": "implementation",
    "post-implementation": "implementation",
}

# An internship goes by its field as often as by who works in it: "Software
# Engineering Intern", "Software Engineer Intern". Elsewhere the two differ, or
# a software engineer would be sent every "Software Engineering Manager".
_WHO_WORKS_IN = {"engineering": "engineer", "development": "developer"}

# Fields a person types for the work itself, though no posting's title is read so.
_FIELDS = {
    frozenset({"software", "engineering"}): "software engineer",
    frozenset({"software", "development"}): "software developer",
}

# Words that only ever say how senior a role is.
_LEVELS = frozenset(
    {
        *("senior", "junior", "mid", "mid-level", "midlevel", "entry-level", "intermediate"),
        "founding",
        *("i", "ii", "iii", "iv", "v", "1", "2", "3", "4", "5", "l1", "l2", "l3", "l4", "l5"),
    }
)
# Words that say it only in front of a role or after it: "Associate Account
# Manager" has a level, "Operations Associate" and "Chief of Staff" have none.
_LEVELS_AT_AN_END = frozenset({"staff", "principal", "lead", "associate", "distinguished"})
SMALL_WORDS = frozenset({"a", "an", "and", "at", "for", "in", "of", "the", "to", "with"})


# One never closed runs to the end.
REMARK = re.compile(r"\([^()]*(?:\)|$)|\[[^\[\]]*(?:\]|$)")
_BETWEEN_TITLES = re.compile(r"[/|;]|\bor\b", re.IGNORECASE)


def _spelled(title: str) -> tuple[str, ...]:
    """The title's words with every spelling of one thing made the same: "VP" is two words."""
    found: list[str] = []
    for word in words(title):
        if found and (joined := _PAIRS.get((found[-1], word))):
            found[-1] = joined
        else:
            found.extend(_SPELLINGS.get(word, word).split())
    if "intern" in found:
        found = [_WHO_WORKS_IN.get(word, word) for word in found]
    return tuple(found)


def _without_levels(title: str) -> frozenset[str]:
    """The words that name the work; those of the level only when there are no others."""
    role, whole = _spelled(role_part(title)), _spelled(title)
    beside = whole[len(role) :]
    if whole[: len(role)] == role and set(beside) <= _LEVELS | _LEVELS_AT_AN_END:
        whole = role  # "Software Engineer, Staff"
    named = [word for word in whole if word not in _LEVELS | SMALL_WORDS]
    while len(named) > 1 and named[0] in _LEVELS_AT_AN_END:
        named.pop(0)
    return frozenset(named or whole)


def _titles_in(typed: str) -> list[str]:
    """Each title in what a person typed as one."""
    without_remarks = REMARK.sub(" ", typed)
    parts = _BETWEEN_TITLES.split(without_remarks if words(without_remarks) else typed)
    # "Mid / Senior Data Analyst" is one title: its first part alone would find every "Mid".
    named = [part for part in parts if not set(_spelled(part)) <= _LEVELS | _LEVELS_AT_AN_END]
    return named or parts


def _has_a_level(title: str) -> bool:
    return not (_LEVELS | _LEVELS_AT_AN_END).isdisjoint(_spelled(title))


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
        frozenset(_without_levels(title) for title in family.titles),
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
        anywhere, in_the_role = frozenset(_spelled(title)), frozenset(_spelled(role_part(title)))
        if not self.searched or not anywhere:
            return True
        return any(
            searched <= (in_the_role if len(searched) == 1 else anywhere)
            for searched in self.searched
        ) or (bool(self.whole_roles) and _without_levels(role_part(title)) in self.whole_roles)


def title_search(typed: Iterable[str]) -> TitleSearch:
    """The search for the titles a person typed: each one, and the families they belong to."""
    searched: set[frozenset[str]] = set()
    whole_roles: set[frozenset[str]] = set()
    for title in (title for each in typed for title in _titles_in(each)):
        named = _without_levels(title)
        if not named:  # nothing but signs: no word to look for
            continue
        work = _without_levels(_FIELDS.get(named, title))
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
