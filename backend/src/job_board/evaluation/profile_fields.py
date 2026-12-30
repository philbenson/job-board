"""A profile as flat fields to mark: ``pay.floor_usd``, ``target_titles`` and the rest.

A section nobody saved has no fields here, so one saved with empty lists is
told from one left unanswered, as the profile itself tells them apart. Lists
become sets of folded items, by the profile's own folding, so case, order and
repeats never count.
"""

from collections.abc import Hashable

from job_board.evaluation.marking import Expected, Found, KeyWords
from job_board.evaluation.person import MadeUpPerson
from job_board.profiles.profile import Profile
from job_board.text.short_text import fold

# Sentences in a person's own words, which the interviewer may put differently.
FREE_TEXT = frozenset({"gaps.apply_with", "gaps.trade_offs", "own_rules.rules"})


def _folded(value: object) -> Hashable:
    if isinstance(value, str):
        return fold(value)
    if isinstance(value, dict):  # an office, a skill or an application
        return tuple((name, _folded(part)) for name, part in value.items())
    if isinstance(value, list):
        return frozenset(_folded(item) for item in value)
    if value is None or isinstance(value, int):  # a part left out, a number or a bool
        return value
    raise TypeError(f"no field of the profile holds a {type(value).__name__}")


def found_fields(profile: Profile) -> dict[str, Found]:
    """Every field of every answered section, folded, free text as its texts in order."""
    fields: dict[str, Found] = {}
    for section, value in profile.model_dump(mode="json").items():
        if isinstance(value, dict):
            for name, part in value.items():
                path = f"{section}.{name}"
                fields[path] = tuple(part) if path in FREE_TEXT else _folded(part)
        elif value:  # the target titles, a bare list that is empty until it is saved
            fields[section] = _folded(value)
    return fields


def expected_fields(person: MadeUpPerson) -> dict[str, Expected]:
    """The fields the person's interview should end with, free text as its key words."""
    return {
        name: KeyWords(person.key_words.get(name, ())) if name in FREE_TEXT else value
        for name, value in found_fields(person.expected).items()
    }
