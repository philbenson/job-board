"""A text as its words, and whether two of them are forms of one."""

import re
import unicodedata

from job_board.tailoring.word_lists import RANKS_WRITTEN_SHORT, SAID_ANYWHERE
from job_board.text.plain_words import holds, in_a_word

# "B.Sc." is "BSc" and "U.S." is "US", and "Node.js" stays. A sentence that ends in one capital
# loses its stop too: "in C. Then" is read as "in C Then".
_LETTERS_WITH_STOPS = re.compile(r"\b(?:(?:[A-Z]|Ph|Ed|Sc)\.)+(?:[A-Z][a-z]{0,2}\b)?\.?(?=\W|$)")
_SHORT_RANK = re.compile(rf"\b({'|'.join(RANKS_WRITTEN_SHORT)})\b\.?", re.I)
# A word with the signs that are part of it, as in C++, .NET, Node.js, R&D and React-Native.
WORD = re.compile(r"(?:(?<!\w)\.(?=[^\W\d_]))?\w(?:[\w'&+#.@-]*[\w+#])?")

# Where what is said of one thing ends: at a stop, at "but", and at a line that opens as a new
# one does.
_ENDS = re.compile(r"[.;](?!\w)|\b(?i:but)\b|\n(?=\W|[A-Z])")


def written_out(text: str) -> str:
    """The text with "B.Sc." as "BSc", "Sr." as "Senior", and an i without a dot as an i."""
    text = text.replace("\u0131", "i")  # as ``quantities`` reads it too
    text = _LETTERS_WITH_STOPS.sub(lambda letters: letters[0].replace(".", ""), text)
    return _SHORT_RANK.sub(lambda rank: RANKS_WRITTEN_SHORT[rank[1].casefold()].title(), text)


def words_of(text: str) -> list[str]:
    return [without_possession(word) for word in WORD.findall(text)]


def stretches(text: str) -> list[str]:
    """The text in parts, read apart: a no or a "helped" in one says nothing of another."""
    return _ENDS.split(text)


def without_possession(word: str) -> str:
    return re.sub(r"'(?:s|S)?$", "", word)


def stem(word: str) -> str:
    """The first letters of a word, which its other forms share: "rebuild" and "rebuilt"."""
    return word[:5]


def stems_of(words: list[str]) -> set[str]:
    return {stem(word) for word in words if word not in SAID_ANYWHERE}


def shares(word: str, stems: set[str], text: str) -> bool:
    """Whether the text, which has these stems, holds the word or another form of it.

    A word that any line may share (``SAID_ANYWHERE``) does not count. One in other letters than
    the Latin ones is looked for as it stands too, since Chinese, for one, puts no spaces
    between its words.
    """
    return not stems_of([word]).isdisjoint(stems) or (not is_latin(word) and holds(text, word))


def is_latin(word: str) -> bool:
    return not any(
        in_a_word(character) and not character.isdigit()
        and not unicodedata.name(character, "").startswith("LATIN ")
        for character in word
    )  # fmt: skip
