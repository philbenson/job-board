"""The titles in what a person typed as one.

They may type a remark, or several titles in one box. The text in brackets is left out,
and what a bar, a semicolon or the word "or" separates is read title by title. A comma and
a dash separate nothing, since "VP, Engineering" is one title.

A slash separates too, and a single word before one is most often short of the role that
follows: "AI/ML Engineer" is an AI engineer and an ML engineer. It may as well be a whole
role, as in "Paralegal/Legal Assistant", so it is also given in ``Typed.alone``. One that is
a role beyond doubt, as "Nurse" is, is a title of its own too. A level before a slash is
left out, since "Lead/Senior Data Analyst" is one title.

What this misses: two words before a slash are a title of their own, so "Machine
Learning/AI Engineer" is anything in machine learning.
"""

import re
from dataclasses import dataclass, field

from job_board.titles.reading import role_part, words
from job_board.titles.role_names import ROLES, role_words
from job_board.titles.title_spelling import LEVELS, LEVELS_AT_AN_END, SMALL_WORDS, spelled

# One never closed runs to the end.
REMARK = re.compile(r"\([^()]*(?:\)|$)|\[[^\[\]]*(?:\]|$)")
_BETWEEN_TITLES = re.compile(r"[|;]|\bor\b", re.IGNORECASE)
_WHAT_IT_IS_OF = re.compile(r"\s(?:of|for|in|to|at)\s", re.IGNORECASE)
# Roles that as often come before another: "Executive Chef", "Head Nurse", "Member
# Services".
_BEFORE_ANOTHER = frozenset({"assistant", "chief", "executive", "head", "member", "partner"})
# Those that say a rank and no work: a "VP" is one of anything.
_RANKS = frozenset({"director", "head", "manager", "president"})


@dataclass(frozen=True)
class Typed:
    """What one entry asks for, kept out of every repr since a person wrote it."""

    titles: tuple[str, ...] = field(repr=False)
    # Single words before a slash, each a role only where a title ends with it.
    alone: frozenset[str] = field(repr=False)


def _names_something(part: str) -> list[str]:
    return [word for word in words(part) if not {*spelled(word)} <= LEVELS]


def _says_only_a_level(part: str) -> bool:
    return {*spelled(part)} <= LEVELS | LEVELS_AT_AN_END


def _is_one_word(part: str) -> bool:
    # As typed or once spelled: "HR" is then two words, and "Front End" one.
    return len(_names_something(part)) == 1 or len({*spelled(part)} - LEVELS) == 1


def _with_the_role_of(word: str, following: str) -> str:
    """The word with what the title after the slash has beside its first words."""
    role = role_part(following)
    if of_what := _WHAT_IT_IS_OF.search(role):
        return word + role[of_what.start() :]
    said = role_words(role)
    if not said or _is_one_word(role):  # "Director, Sales"
        return word + following.strip().removeprefix(role)
    return f"{word} {said[-1]}"


def _names_its_field(title: str) -> bool:
    """Whether a title has its field apart from its role: "Director of Sales", "Director, Sales"."""
    role = role_part(title)
    return _WHAT_IT_IS_OF.search(role) is not None or _is_one_word(role)


def _between_slashes(part: str) -> tuple[list[str], set[str]]:
    beside = [each for each in part.split("/") if _names_something(each)]
    beside = [each for each in beside if not _says_only_a_level(each)] or beside
    if any({*words(each)} <= SMALL_WORDS for each in beside):  # "A/B Testing"
        return [part], set()
    titles: list[str] = []
    alone: set[str] = set()
    following: str | None = None
    for each in reversed(beside):
        title = each
        # Empty where two words are a level together: "Mid Level".
        said = [word for word in spelled(each) if word not in LEVELS]
        if said and _is_one_word(each) and following is not None:
            title = _with_the_role_of(each.strip(), following)
            if not (said[-1] in _RANKS and _names_its_field(following)):
                alone |= {said[-1]} if len(said) == 1 else set()  # "HR" is two, and no role
                # "VP" is two words once spelled, and a role whatever follows it.
                if said[-1] in (ROLES if len(said) > 1 else ROLES - _BEFORE_ANOTHER):
                    titles.append(each)
        elif not _is_one_word(each):
            following = each
        titles.append(title)
    return titles[::-1] or [part], alone - LEVELS_AT_AN_END


def read_typed(typed: str) -> Typed:
    without_remarks = REMARK.sub(" ", typed)
    titles: list[str] = []
    alone: set[str] = set()
    for part in _BETWEEN_TITLES.split(without_remarks if words(without_remarks) else typed):
        found, roles = _between_slashes(part)
        titles += found
        alone |= roles
    # "Mid / Senior Data Analyst" is one title: its first part alone would find every "Mid".
    named = [title for title in titles if not _says_only_a_level(title)]
    return Typed(tuple(named or titles), frozenset(alone))
