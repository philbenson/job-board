"""Whether words a model says it copied from a person's resume or profile are there.

A model's word alone does not make something they lack into something they have. A fit may
rest on the resume or on the skills in the profile. No other part of the profile says what
a person has: the rest is what they look for, lack or refuse.

It is a check of the words, not of what is made of them: "I excel at" holds "Excel", and
"no experience with Go" holds "experience with Go". The page shows both, and the person
judges.

A fit that is refused was paid for, so what only the laying out of a page changes is no
difference (see ``job_board.text.plain_words``).
"""

from typing import Literal

from job_board.profiles.profile import Profile
from job_board.profiles.profile_text import profile_text
from job_board.text.plain_words import (
    holds,
    holds_over_breaks,
    in_a_word,
    is_money,
    on_one_line,
    plain,
    with_breaks_marked,
)

Source = Literal["resume", "profile"]

# Words that say nothing alone. The list is English, so such a word of another language is
# let through. "It" and "us" are not on it, since IT and US do say something.
_SAY_NOTHING = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "had", "has", "have",
        "i", "in", "is", "my", "no", "not", "of", "on", "or", "our", "that", "the", "their",
        "these", "they", "this", "those", "to", "was", "we", "were", "with", "you", "your",
    }
)  # fmt: skip


def skill_lines(profile: Profile) -> str:
    """The skills in a profile, worded as the model reads them: all of it that a fit may rest on.

    The model is sent the whole profile. No fit rests on a section that the profile gains
    until it is added here and in ``prompt.py``.
    """
    skills = profile_text(Profile(skills=profile.skills)).splitlines()
    return "\n".join(skills[1:])  # the first line is this service's own heading


class OwnWords:
    def __init__(self, *, resume: str, skills: str) -> None:
        self._resume = with_breaks_marked(plain(resume))
        self._skills = on_one_line(plain(skills))

    def source_of(self, words: str) -> Source | None:
        """Which of the two the words were copied from, the resume first, or None for neither."""
        bare = _without_what_is_around(on_one_line(plain(words)))
        if _SAY_NOTHING.issuperset(bare.split()):  # true of no words at all too
            return None
        if holds_over_breaks(self._resume, bare):
            return "resume"
        return "profile" if holds(self._skills, bare) else None


def _without_what_is_around(words: str) -> str:
    """The words without the quotes, brackets and marks a model may put around them.

    What is written onto a word stays: .NET, $3, 40%, C++ and C#.
    """
    inside = [place for place, character in enumerate(words) if in_a_word(character)]
    if not inside:
        return ""
    start, end = inside[0], inside[-1] + 1
    if words[:start].endswith(".") or is_money(words[:start][-1:]):
        start -= 1
    while is_money(words[end : end + 1]) or words[end : end + 1] in ("+", "#", "%"):
        end += 1
    return words[start:end]
