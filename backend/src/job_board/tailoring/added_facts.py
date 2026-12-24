"""What a line written for a tailored resume says that the person's own text does not.

This is the rule the whole feature rests on: a tailored resume reorders, cuts and rewords,
and never adds a fact. The model is told so too, but a model can be wrong, or be led by a
posting, so nothing it writes is shown as a person's until this has read it. It knows a
line and the lines of their resume it says it rests on, and nothing else: not the posting,
not their profile, not the rest of the resume.

It refuses a line that holds, and its source does not, a number, amount or date; a name; a
word of a title, a rank or a degree; or a no. What it cannot read it does not trust: in
another language than English a line may use only the words of its source, and a line with
a link, an address or a telephone number stands only as a whole copy. When in doubt it
refuses, and the person's own words are shown instead.

**What it cannot catch.** It compares words and does not understand them. So it lets
through a claim made in ordinary words, such as "led" for "helped with"; a meaning made
stronger; two true facts of the source joined into a false one; and what a line leaves out.
Only the person can tell those, which is why the page asks them to read each line against
their own. ``tests/invented_rewordings.txt`` holds examples of all of them as its limits.
"""

import re
import unicodedata
from typing import Literal

from job_board.plain_words import holds, in_a_word, on_one_line, plain, unbroken
from job_board.tailoring.quantities import Quantity, quantities
from job_board.tailoring.word_lists import (
    ENDINGS_OF_A_NAME,
    ENGLISH_WORDS,
    NAMES_WRITTEN_SMALL,
    NEGATION,
    ORDINARY_WORDS_TOO,
    RANKS_WRITTEN_SHORT,
    SAID_ANYWHERE,
    TITLE_WORDS,
    WORDS_OF_OTHER_LANGUAGES,
    is_a_form_of_a_verb,
    may_open_a_line,
    stem,
)

type Added = Literal["contact", "number", "unread", "title", "name", "negation", "nothing"]

_ADDRESS = re.compile(
    r"\S@\S|https?:|\bwww\.|\b[\w-]+\.(?:com|org|net|io|dev|me|co|edu|gov|app|ai|info|uk|ca|de|fr)/\S"
)
_TELEPHONE = re.compile(r"(?<![\w.])\+?\(?\d(?:[ ().-]{0,3}\d){6,14}(?!\w)")
_THOUSANDS = re.compile(r"\d{1,3}(?: \d{3})+")
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
# "B.Sc." is "BSc" and "U.S." is "US". Never "Node.js", nor a sentence that ends in a letter.
_LETTERS_WITH_STOPS = re.compile(r"\b(?:(?:[A-Z]|Ph|Ed|Sc)\.)+(?:[A-Z][a-z]{0,2}\b)?\.?(?=\W|$)")
_SHORT_RANK = re.compile(rf"\b({'|'.join(RANKS_WRITTEN_SHORT)})\b\.?", re.I)
# A word with the signs that are part of it, as in C++, .NET, Node.js, R&D and React-Native.
_WORD = re.compile(r"(?:(?<!\w)\.(?=[^\W\d_]))?\w(?:[\w'&+#.@-]*[\w+#])?")
_OPENS_A_SENTENCE = re.compile(r"(?:^|[.!?:;|\u3002\uff01\uff1f])[^\w.]*$")
_JOINED_NAMES = re.compile("-(?:and|or|to)-")  # "Oracle-to-PostgreSQL" is two names
_HAS_A_SIGN = re.compile(r"[^\W_][&+#.@_]|[+#]")
_NEGATION = re.compile(NEGATION, re.I)
# What a "no" is said of: the words after it, up to the end of the sentence, or to a line
# that opens as a new one does. "A codebase that had none" says it of what came before.
_SAID_NO_OF = re.compile(
    rf"(?!(?i:none)\b(?! of\b))(?i:{NEGATION})(.*?)"
    r"(?:[.;](?!\w)|\b(?i:but)\b|\n(?=\W|[A-Z])|$)",
    re.S,
)


def added_fact(line: str, own: str) -> Added | None:
    """What kind of thing the line says that ``own`` does not, or None when it may stand.

    ``own`` is the text of the lines it rests on, as ``own_lines.text_of`` gives it.
    """
    if _is_a_copy(line, own):
        return None
    if _holds_contact_details(line) or _holds_contact_details(own):
        return "contact"
    source = _Source(own)
    said, rest = quantities(line)
    if not said <= source.may_be_said:
        return "number"
    rest = _written_out(rest)
    named = _words(rest)
    words = [word.casefold() for word in named]
    if any(not _is_latin(word) and not source.holds(word) for word in words):
        return "unread"
    if any(word in TITLE_WORDS and word not in source.titles for word in _titles(words)):
        return "title"
    if any(not _may_be_named(word, opens, source) for word, opens in _words_in_place(rest)):
        return "name"
    if _says_a_no_otherwise(plain(line), source):
        return "negation"
    if _is_in_another_language(named, source) and any(not source.holds(word) for word in words):
        return "unread"
    if not said and not any(source.shares(word) for word in words):
        return "nothing"
    return None


class _Source:
    """The person's own text, read once for all that a line is asked."""

    def __init__(self, own: str) -> None:
        readings = unbroken(plain(_written_out(own), keep_case=True))
        self.with_capitals = [on_one_line(reading) for reading in readings]
        self._folded = [reading.casefold() for reading in self.with_capitals]
        self.plain = readings[0]
        self.words = [word for reading in self.with_capitals for word in _words(reading)]
        words = [word.casefold() for word in self.words]
        self.titles = set(_titles(words))
        self._stems = _stems(words)
        self.says_a_no = _NEGATION.search(self._folded[0]) is not None
        said = {quantity for reading in unbroken(own) for quantity in quantities(reading)[0]}
        if self.says_a_no:
            said.add(Quantity("0"))  # "no downtime" is "zero downtime"
        self.may_be_said = {weaker for quantity in said for weaker in quantity.and_weaker()}

    def holds(self, word: str) -> bool:
        return any(holds(reading, word) for reading in self._folded)

    def shares(self, word: str) -> bool:
        return any(_shares(word, self._stems, reading) for reading in self._folded)

    def names(self, word: str) -> bool:
        """Whether the text has the word as a name: with a capital, if it is a plain word too."""
        if word.casefold() not in ORDINARY_WORDS_TOO:
            return self.holds(word.casefold())
        spellings = (word.capitalize(), word.upper())
        return any(holds(text, spelling) for text in self.with_capitals for spelling in spellings)


def _is_a_copy(line: str, own: str) -> bool:
    """Whether the line is one of the lines it rests on, or all of them, however laid out."""
    copied = on_one_line(plain(line))
    whole = [on_one_line(plain(text)) for text in (own, *own.splitlines())]
    return copied != "" and copied in whole


def _holds_contact_details(text: str) -> bool:
    text = plain(text)
    if _ADDRESS.search(text):
        return True
    return any(
        not _THOUSANDS.fullmatch(number) and not _YEAR.search(number)
        for number in _TELEPHONE.findall(text)
    )


def _written_out(text: str) -> str:
    """The text with "B.Sc." as "BSc" and "Sr." as "Senior"."""
    text = _LETTERS_WITH_STOPS.sub(lambda letters: letters[0].replace(".", ""), text)
    return _SHORT_RANK.sub(lambda rank: RANKS_WRITTEN_SHORT[rank[1].casefold()].title(), text)


def _words(text: str) -> list[str]:
    return [_without_possession(word) for word in _WORD.findall(text)]


def _words_in_place(text: str) -> list[tuple[str, bool]]:
    """Each word of the text, and whether it opens the line or a sentence in it."""
    return [
        (_without_possession(found[0]), bool(_OPENS_A_SENTENCE.search(text, 0, found.start())))
        for found in _WORD.finditer(text)
    ]


def _without_possession(word: str) -> str:
    return re.sub(r"'(?:s|S)?$", "", word)


def _titles(words: list[str]) -> list[str]:
    """The words and the parts of those with a hyphen, each as one and not as several."""
    parts = [part for word in words for part in {word, *word.split("-")}]
    return [*parts, *(part.removesuffix("s") for part in parts)]


def _stems(words: list[str]) -> set[str]:
    return {stem(word) for word in words if word not in SAID_ANYWHERE}


def _shares(word: str, stems: set[str], text: str) -> bool:
    """Whether a text with these stems has the word in a form of it, and it is no word of any line.

    What parts no words with spaces has no stems, and there the word is looked for as it stands.
    """
    return not _stems([word]).isdisjoint(stems) or (not _is_latin(word) and holds(text, word))


def _is_latin(word: str) -> bool:
    return not any(
        in_a_word(character) and not character.isdigit()
        and not unicodedata.name(character, "").startswith("LATIN ")
        for character in word
    )  # fmt: skip


def _may_be_named(word: str, opens: bool, source: _Source) -> bool:
    """Whether the word is no name, or one the person's own text has."""
    small = word.casefold()
    has_a_capital = word != small
    if word == "I" or not (has_a_capital or small in NAMES_WRITTEN_SMALL or _HAS_A_SIGN.search(word)
                           or any(map(str.isdigit, word))):  # fmt: skip
        return True
    if any(source.names(form) for form in _forms(word)):
        return True
    first, _, rest = word.partition("-")
    if (
        opens
        and word[1:] == small[1:]
        and (may_open_a_line(small) or may_open_a_line(first.casefold()))
    ):
        return True
    if rest in ENDINGS_OF_A_NAME:
        return _may_be_named(first, opens, source)
    joined = _JOINED_NAMES.split(word)
    return len(joined) > 1 and all(_may_be_named(name, opens, source) for name in joined)


def _forms(word: str) -> tuple[str, ...]:
    """The name as one and as several: APIs and API."""
    return (word, word.removesuffix("s"), f"{word}s")


def _says_a_no_otherwise(line: str, source: _Source) -> bool:
    """Whether the line says a no that its source does not, or leaves out the one it has."""
    if _NEGATION.search(line):
        return not source.says_a_no
    words = _words(line)
    return any(
        _shares(word, _stems(_words(said_of)), said_of)
        for said_of in map(str.casefold, _SAID_NO_OF.findall(source.plain))
        for word in words
    )


def _is_in_another_language(words: list[str], source: _Source) -> bool:
    """Whether the small words of the line, or where it has none, of its source, are not English.

    With none in either, as in a list of skills, a line is held to the rules for English.
    """
    return (_english_over_others(words) or _english_over_others(source.words)) < 0


def _english_over_others(words: list[str]) -> int:
    """How many words more are English. The "Sur" of "Banco del Sur" is a name, and no word."""
    return sum(
        (word.casefold() in ENGLISH_WORDS or is_a_form_of_a_verb(word.casefold()))
        - (word in WORDS_OF_OTHER_LANGUAGES)
        for word in words
    )
