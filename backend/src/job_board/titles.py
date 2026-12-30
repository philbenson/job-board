"""Reading a job title: its whole words, and the part of it that names the role.

Pure functions of text: no database, no profile and no list of words.

Invariant: words are compared whole and folded as the profile folds its texts,
so "unity" is not in "Opportunity", and case, a Latin letter's accents or a
character that is drawn as nothing never matters. Both sides of a comparison go through ``words``.

Every reading starts from ``shown``, so none reads more than ``LONGEST_TITLE``
characters of a title. What is kept, shown and sent to a model is the whole of it.

What this reading gets wrong: "front-end", "front end" and "frontend" are three
different readings, a typing slip such as "Jr.Engineer" is one word, and a
title that puts the place first ("Remote - Engineer") has the place for its
role part, which ``role_of`` in ``searches/role_names.py`` looks past. A title
longer than ``LONGEST_TITLE`` may end in half a word.
"""

import re
import unicodedata

from job_board.text.short_text import fold
from job_board.text.unseen_characters import UNSEEN

# A board may send a title of any length, and some readings compare each of its
# words with every other. No job's title is as long as this.
LONGEST_TITLE = 500

# Other characters that show as a hyphen, an apostrophe or a dash, and the wide
# signs that Japanese and Chinese boards write, each as the plain one.
_PLAIN = str.maketrans(
    {
        **{"\u2010": "-", "\u2011": "-", "\u2019": "'", "\u2015": "\u2014"},
        **{"\uff08": "(", "\uff09": ")", "\uff3b": "[", "\uff3d": "]"},
        **{"\uff0c": ",", "\uff1a": ":", "\uff1b": ";", "\uff5c": "|"},
    }
)

# One character of a word's body, once _separated has left only letters,
# digits, marks, white space and the five characters that can join or end a word.
_BODY = r"[^\s.+#'\-]"
_WORD = re.compile(
    rf"{_BODY}(?:\+\+|\#)"  # one letter and its sign: c++, c#
    # A body, joined by single points, hyphens or apostrophes, with the one
    # leading point of .net kept: node.js, go-to-market, driver's.
    rf"|\.?{_BODY}+(?:[.'\-]{_BODY}+)*"
)

_BRACKETS = {"(": ")", "[": "]", "{": "}"}
# What ends the role part. A hyphen does only with white space beside it or
# doubled, and not when it hangs for a second half: "Front- and Back-End". A
# middle dot does unless it stands between two letters, where Catalan writes it,
# and a semicolon unless it is the end of an ampersand written for a web page.
_ROLE_END = re.compile(
    r"[,:|@(\[{\u2013\u2014\u2022]|(?<!\w)\u00b7|\u00b7(?!\w)|(?<!&amp)(?<!&#038);"
    r"|\s-|-\s(?!\s*(?:and|or)\b)|--",
    re.IGNORECASE,
)
_BETWEEN_PARTS = re.compile(rf"{_ROLE_END.pattern}|[)\]}}]", re.IGNORECASE)
_BEFORE_A_ROLE = " \t\r\n\u00a0,:;|@-\u2013\u2014\u2022\u00b7)]}"


def shown(title: str) -> str:
    """As much of the title as is read, with plain signs and nothing that is drawn as nothing."""
    return "".join(c for c in title[:LONGEST_TITLE] if c not in UNSEEN).translate(_PLAIN)


def _without_accents(text: str) -> str:
    """The text with each Latin letter bare, since a title is typed with its accents or not.

    Another script's marks stay: without its vowel signs a Hindi word is another word.
    """
    if text.isascii():
        return text
    kept: list[str] = []
    on_a_latin_letter = False
    for character in unicodedata.normalize("NFD", text):
        if unicodedata.combining(character):
            if on_a_latin_letter:
                continue
        else:
            on_a_latin_letter = unicodedata.name(character, "").startswith("LATIN ")
        kept.append(character)
    return unicodedata.normalize("NFC", "".join(kept))


def _separated(text: str) -> str:
    """The text with every character that cannot be in a word made a space."""
    kept: list[str] = []
    for character in text:
        in_a_word = character.isalnum() or (
            # A mark belongs to the letter before it, and alone is no word.
            unicodedata.category(character).startswith("M")
            and bool(kept)
            and (kept[-1].isalnum() or unicodedata.category(kept[-1]).startswith("M"))
        )
        kept.append(character if in_a_word or character in ".+#'-" else " ")
    return "".join(kept)


def words(title: str) -> tuple[str, ...]:
    """The title's whole words in order, folded, with no accent on a Latin letter.

    ``c++``, ``c#``, ``.net``, ``node.js`` and hyphenated words are one word
    each, so "go-to-market" never holds the word "go". A slash separates.
    """
    return tuple(_WORD.findall(_separated(_without_accents(fold(shown(title))))))


def role_part(title: str) -> str:
    """The title up to where a team, a place or a remark begins, as it was written.

    It ends at the first comma, colon, semicolon, bar, at sign, bullet, spaced
    hyphen, dash or opening bracket.
    Brackets a title starts with ("[Remote] Engineer") are passed over first.
    A title that is nothing but brackets is read from inside the first.
    """
    rest = shown(title).lstrip(_BEFORE_A_ROLE)
    inside = ""
    while rest and rest[0] in _BRACKETS:
        # The first closing bracket of its kind; one left over from brackets
        # inside brackets is passed over with the separators.
        end = rest.find(_BRACKETS[rest[0]])
        if end == -1:  # never closed, so there is no telling where it ends: only it goes
            end = 0
        inside = inside or rest[1:end]
        rest = rest[end + 1 :].lstrip(_BEFORE_A_ROLE)
    rest = rest or inside.lstrip(_BEFORE_A_ROLE + "".join(_BRACKETS))
    end_of_role = _ROLE_END.search(rest)
    return (rest if end_of_role is None else rest[: end_of_role.start()]).strip()


def parts(title: str) -> list[str]:
    """What stands between the signs that end a role part, in order, as it was written."""
    return [part for part in _BETWEEN_PARTS.split(shown(title)) if part.strip()]


def contains(title_words: tuple[str, ...], phrase_words: tuple[str, ...]) -> bool:
    """Whether the phrase is in the title as consecutive whole words; an empty one never is."""
    length = len(phrase_words)
    return length > 0 and any(
        title_words[start : start + length] == phrase_words
        for start in range(len(title_words) - length + 1)
    )
