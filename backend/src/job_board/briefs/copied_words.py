"""Whether words a model says it copied from a person's resume or profile are there.

A brief says where a person fits a job and gives the words it rests on. This is the
plain check that the words are theirs, so that what they lack is not written up as
something they have on the word of the model alone. A fit may rest on the resume or on
the skills in the profile. No other part of the profile says what a person has: the
rest is what they look for, lack or refuse.

It is a check of the words, not of what is made of them: "no experience with Go" holds
the words "experience with Go", and "I excel at" holds "Excel". The page shows the words
beside what is made of them, and the person judges.

A fit that is refused was paid for, so what only the laying out of a page changes is no
difference: case, accents, line breaks, bullets, the punctuation between words, and which
dash or quotation mark it has.
"""

import re
import unicodedata
from typing import Literal

from job_board.profiles import Profile
from job_board.scoring.profile_text import profile_text

Source = Literal["resume", "profile"]

_ACCENTS_AND_INVISIBLE = {"Mn", "Cf"}
_PICTURES = {"So", "Co"}  # bullets, among them those that only a font of symbols can draw
# Marks written in the place of one another, each read as the plainest of them, and the
# marks that keep what stands beside them apart, read as a space.
_READ_AS = str.maketrans(
    {
        **dict.fromkeys(
            '"`\u00ab\u00b4\u00bb\u02bb\u02bc\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u2032\u2033'
            "\u2039\u203a\uff02\uff07",
            "'",
        ),
        "\u2212": "-",  # the minus sign
        **dict.fromkeys("*\u00b7\u2014\u2015\u2022\u2023\u2043", " "),  # long dashes and bullets
    }
)
# What ends a word, or stands between two: full stops and commas that no letter or digit
# follows, dots for words left out, and a hyphen that is a dash or a bullet.
_BETWEEN_WORDS = re.compile(r"\.{2,}|[.,;:!?\u3001\u3002]+(?!\w)|(?<!\w)-+|-+(?!\w)")
# A word broken over two lines. Never between digits: "3-5" would read as 35.
_BROKEN_WORD = re.compile(r"(?<=[^\W\d_])-\n\s*(?=[^\W\d_])")
_BROKEN_AT_A_HYPHEN = re.compile(r"(?<=\w)-\n\s*(?=\w)")
# How the characters are named of the scripts that put no space between words.
_WITHOUT_SPACES = (
    "CJK ",
    "IDEOGRAPHIC ",
    "HIRAGANA ",
    "KATAKANA",  # and the marks it shares with Hiragana, named after both
    "COMBINING KATAKANA",
    "THAI ",
    "LAO ",
    "KHMER ",
    "MYANMAR ",
)
# Korean spaces its words, but writes particles onto their ends.
_WITHOUT_SPACES_AFTER = (*_WITHOUT_SPACES, "HANGUL ")
# A sign written onto the end of a word or a number is part of it: C++, C#, 5+.
_SIGNED = re.compile(r"[a-z0-9+#][+#]")
# Words that say nothing alone. The list is short and English, so such a word of another
# language is let through. "It" and "us" are not on it, since IT and US do say something.
_SAY_NOTHING = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "had", "has", "have",
        "i", "in", "is", "my", "no", "not", "of", "on", "or", "our", "that", "the", "their",
        "these", "they", "this", "those", "to", "was", "we", "were", "with", "you", "your",
    }
)  # fmt: skip


def skill_lines(profile: Profile) -> str:
    """The skills in a profile, as the model is sent them: all of it that a fit may rest on.

    They are named here as what is let in, so any other section stays out, and so does one
    the profile gains, until it is added here and in what the model is told.
    """
    skills = profile_text(Profile(skills=profile.skills)).splitlines()
    return "\n".join(skills[1:])  # the first line is a heading, which is this service's own


class OwnWords:
    """The resume and the skills of one person, read once for all the words held to them."""

    def __init__(self, *, resume: str, skills: str) -> None:
        self._resume = _readings(resume)
        self._skills = _on_one_line(_plain(skills))

    def source_of(self, words: str) -> Source | None:
        """Which of the two the words were copied from, the resume first, or None for neither."""
        bare = _without_what_is_around(_on_one_line(_plain(words)))
        if _SAY_NOTHING.issuperset(bare.split()):  # as it is of no words at all
            return None
        if any(_holds(reading, bare) for reading in self._resume):
            return "resume"
        return "profile" if _holds(self._skills, bare) else None


def _readings(resume: str) -> list[str]:
    """The resume as it reads, and with the words its lines broke at a hyphen joined again.

    The hyphen may be the word's own, as in "full-stack", or only the line's, so there is a
    reading for each.
    """
    plain = _plain(resume)
    readings = (plain, _BROKEN_WORD.sub("", plain), _BROKEN_AT_A_HYPHEN.sub("-", plain))
    return [_on_one_line(reading) for reading in readings]


def _plain(text: str) -> str:
    """The text without case, accents, bullets, what is invisible, or its kinds of dash and quote.

    The marks of a script without spaces are no accents: without them it would be other words.
    """
    text = text.replace("\u00ad\n", "-\n")  # an invisible hyphen shows where a line breaks at it
    kept: list[str] = []
    for character in unicodedata.normalize("NFKD", text.translate(_READ_AS)).casefold():
        category = unicodedata.category(character)
        if category in _PICTURES:
            kept.append(" ")
        elif category == "Pd":
            kept.append("-")
        elif category not in _ACCENTS_AND_INVISIBLE or _is_of(character, _WITHOUT_SPACES):
            kept.append(character)
    return unicodedata.normalize("NFC", "".join(kept))  # a Korean syllable is whole again


def _on_one_line(text: str) -> str:
    """The text with a space alone between its words, and nothing where their script puts none."""
    kept: list[str] = []
    for word in _BETWEEN_WORDS.sub(" ", text).split():
        if kept and not any(_is_of(side, _WITHOUT_SPACES) for side in (kept[-1][-1], word[0])):
            kept.append(" ")
        kept.append(word)
    return "".join(kept)


def _without_what_is_around(words: str) -> str:
    """The words without the quotes, brackets and marks a model may put around them.

    What is written onto a word stays: the full stop of .NET, the sign of $3 or 40%, and the
    end of C++ and C#.
    """
    inside = [place for place, character in enumerate(words) if _in_a_word(character)]
    if not inside:
        return ""
    start, end = inside[0], inside[-1] + 1
    if words[:start].endswith(".") or _is_money(words[:start][-1:]):
        start -= 1
    while _is_money(words[end : end + 1]) or words[end : end + 1] in ("+", "#", "%"):
        end += 1
    return words[start:end]


def _holds(text: str, words: str) -> bool:
    """Whether the text holds the words, whole.

    So ``Java`` is not found in ``JavaScript``, ``C`` in ``C++``, ``React`` in ``React-Native``
    or ``5M`` in ``$3.5M``. Nor is ``2019`` in ``2019-2021``: a range is one thing, and half of
    it may say what the whole does not.
    """
    padded = f"  {text}  "  # so that two characters stand on each side of whatever is found
    start = padded.find(words)
    while start != -1:
        end = start + len(words)
        begun_before = _goes_on(padded[start], padded[start - 1], padded[start - 2])
        goes_on_after = _SIGNED.match(padded, end - 1) or _goes_on(
            padded[end - 1], padded[end], padded[end + 1], unspaced=_WITHOUT_SPACES_AFTER
        )
        if not begun_before and not goes_on_after:
            return True
        start = padded.find(words, start + 1)
    return False


def _goes_on(
    edge: str, beside: str, beyond: str, *, unspaced: tuple[str, ...] = _WITHOUT_SPACES
) -> bool:
    """Whether the word that ends in ``edge`` goes on to what is ``beside`` it, then ``beyond``.

    Next to a letter of an ``unspaced`` script nothing says so, and it is taken to have ended.
    """
    if not _in_a_word(edge) or _is_of(edge, unspaced) or _is_of(beside, unspaced):
        return False
    if beside in ".,":
        return edge.isdigit() and beyond.isdigit()
    return _in_a_word(beside) or (beside in "-&_+#" and _in_a_word(beyond))


def _in_a_word(character: str) -> bool:
    """Whether it is a letter, a mark upon one, or a digit."""
    return unicodedata.category(character)[0] in "LMN"


def _is_money(sign: str) -> bool:
    return sign != "" and unicodedata.category(sign) == "Sc"


def _is_of(character: str, scripts: tuple[str, ...]) -> bool:
    return unicodedata.name(character, "").startswith(scripts)
