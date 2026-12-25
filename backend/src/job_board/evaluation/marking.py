"""Marking what was found against what was expected, field by field, with no model.

A field is marked one of four ways:

- ``right``: it holds what was expected. Nothing where nothing was expected is right.
- ``missing``: the field is absent, or holds nothing where something was
  expected. An absent field is missing even when it was expected to hold
  nothing: an empty answer is not the same as one never given.
- ``guess``: it was filled without being asked for. Its source never gave it,
  or it was not expected at all, or it holds everything expected and more. A
  right value nobody gave is still a guess.
- ``wrong``: anything else. A list that lacks an expected item is wrong even
  when it holds an invented one besides, so a guess inside it is not counted.

Beside its mark, a field can be an *early guess*: filled before its source gave
it, though the source gave it later. One still marked a guess is not named
there too, so the two counts never hold the same field.

A name or a number is right only when it is equal, and a list only when it
holds the same items, in any order; the caller folds them first. Free text,
expected as ``KeyWords``, is marked by how many items there are and by the key
words of each, in any case and inside longer words.

What an approximate mark cannot see: whether a free text says the opposite of
what was meant while using its key word, what else it claims beside it, or
that one item covers two expected ones, which only the count catches. Nor can
a mark tell a near name from a different one: "Postgres" where "PostgreSQL"
was expected is wrong.
"""

from collections.abc import Collection, Hashable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

type Outcome = Literal["right", "wrong", "missing", "guess"]


@dataclass(frozen=True)
class KeyWords:
    """Free text, expected by its key words: for each item, words any one of which shows it."""

    items: tuple[tuple[str, ...], ...]


# A list is a frozenset of its folded items; free text found is a tuple of texts.
type Found = Hashable
type Expected = Hashable | KeyWords


@dataclass(frozen=True)
class Marks:
    """The outcome of each field marked, how many of them were expected, and the early guesses."""

    outcomes: Mapping[str, Outcome]
    expected: int
    # The fields filled before they were given, not counting any marked a guess.
    early: tuple[str, ...] = ()

    def count(self, outcome: Outcome) -> int:
        return sum(each == outcome for each in self.outcomes.values())

    def named(self, outcome: Outcome) -> list[str]:
        return [name for name, each in self.outcomes.items() if each == outcome]

    @property
    def share_right(self) -> float:
        """Fields right out of fields expected, from 0 to 1. Guesses are counted apart."""
        return self.count("right") / self.expected if self.expected else 1.0


def _holds_nothing(value: object) -> bool:
    """True for null and an empty list. False and 0 are answers, so they hold something."""
    if isinstance(value, KeyWords):
        return not value.items
    return value is None or (isinstance(value, frozenset | tuple) and not value)


def filled(found: Mapping[str, Found]) -> set[str]:
    """The fields that hold something."""
    return {name for name, value in found.items() if not _holds_nothing(value)}


def _shows(text: str, words: Iterable[str]) -> bool:
    return any(word.casefold() in text.casefold() for word in words)


def _free_text_holds(expected: KeyWords, found: tuple[str, ...]) -> bool:
    """True when every expected item is shown by some text found."""
    return all(any(_shows(text, words) for text in found) for words in expected.items)


def _matches(expected: Expected, found: Found) -> bool:
    if isinstance(expected, KeyWords):
        return (
            isinstance(found, tuple)
            and len(found) == len(expected.items)
            and _free_text_holds(expected, found)
            and all(any(_shows(text, words) for words in expected.items) for text in found)
        )
    return expected == found


def _holds_more(expected: Expected, found: Found) -> bool:
    """True when ``found`` holds everything expected and something nobody expected."""
    if _holds_nothing(expected):
        return not _holds_nothing(found)
    if isinstance(expected, KeyWords):
        return (
            isinstance(found, tuple)
            and len(found) > len(expected.items)
            and _free_text_holds(expected, found)
        )
    return isinstance(expected, frozenset) and isinstance(found, frozenset) and expected < found


def _outcome(expected: Expected, found: Found, *, given: bool) -> Outcome:
    if _holds_nothing(found):
        return "right" if _holds_nothing(expected) else "missing"
    if not given or _holds_more(expected, found):
        return "guess"
    return "right" if _matches(expected, found) else "wrong"


def mark(
    expected: Mapping[str, Expected],
    found: Mapping[str, Found],
    given: Collection[str],
    filled_early: Collection[str] = (),
) -> Marks:
    """Marks every field expected, then every field found that was not.

    ``given`` names the fields whose values the source gave; a field holding
    anything outside it is a guess. A field expected to hold nothing is named
    in ``expected`` with an empty value; one not named there must stay absent.
    ``filled_early`` names the fields that held something before they were given.
    """
    outcomes: dict[str, Outcome] = {
        name: _outcome(value, found[name], given=name in given) if name in found else "missing"
        for name, value in expected.items()
    }
    outcomes.update((name, "guess") for name in found if name not in expected)
    early = tuple(
        name for name, each in outcomes.items() if name in filled_early and each != "guess"
    )
    return Marks(outcomes, len(expected), early)
