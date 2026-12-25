"""Text as its words alone, whatever the page they were laid out on, and whether it holds some.

What a model wrote is compared with a person's own text here, so what only the laying out
of a page changes is no difference: case, accents, line breaks, bullets, the punctuation
between words, and which dash or quotation mark it has.

Words are compared whole: ``Java`` is not in ``JavaScript``. Scripts that put no space
between words are the exception, since nothing there says where a word ends.
"""

import re
import unicodedata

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
_BREAK = "\ue000"  # stands for such a break: a private character, and ``plain`` leaves none
_TWO_LETTERS = re.compile(r"[^\W\d_]{2}")
_BOTH_IN_WORDS = re.compile(r"\w{2}")
# How the characters are named of the scripts that put no space between words.
WITHOUT_SPACES = (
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
WITHOUT_SPACES_AFTER = (*WITHOUT_SPACES, "HANGUL ")
# A sign written onto the end of a word or a number is part of it: C++, C#, 5+.
_SIGNED = re.compile(r"[A-Za-z0-9+#][+#]")


def plain(text: str, *, keep_case: bool = False) -> str:
    """The text without case, accents, bullets, what is invisible, or its kinds of dash and quote.

    The marks of a script without spaces are no accents: without them it would be other words.
    """
    text = text.replace("\u00ad\n", "-\n")  # an invisible hyphen shows where a line breaks at it
    text = unicodedata.normalize("NFKD", text.translate(_READ_AS))
    kept: list[str] = []
    for character in text if keep_case else text.casefold():
        category = unicodedata.category(character)
        if category in _PICTURES:
            kept.append(" ")
        elif category == "Pd":
            kept.append("-")
        elif category not in _ACCENTS_AND_INVISIBLE or is_of(character, WITHOUT_SPACES):
            kept.append(character)
    return unicodedata.normalize("NFC", "".join(kept))  # a Korean syllable is whole again


def unbroken(text: str) -> tuple[str, ...]:
    """Plain text as it reads, and with the words its lines broke at a hyphen joined again.

    The hyphen may be the word's own, as in "full-stack", or only the line's, so there is a
    reading for each.
    """
    return text, _BROKEN_WORD.sub("", text), _BROKEN_AT_A_HYPHEN.sub("-", text)


def with_breaks_marked(text: str) -> str:
    """Plain text on one line, for ``holds_over_breaks``: marked where a line broke at a hyphen."""
    return on_one_line(_BROKEN_AT_A_HYPHEN.sub(_BREAK, text))


def holds_over_breaks(marked: str, words: str) -> bool:
    """Whether the text holds the words, whole, with each of its breaks read in its own way.

    The hyphen at a break may be the word's own, as in "full-stack", only the line's, or one
    that ends a word, as in "front- and back-end". One line can end in each of them.
    """
    padded = f"  {marked.replace(_BREAK, ' ')}  "
    return any(
        _stands_alone(padded, found.start(1) + 2, found.end(1) + 2)
        for found in _over_breaks(words).finditer(marked)
    )


def _over_breaks(words: str) -> re.Pattern[str]:
    """Finds the words wherever they begin, with a break in the place of a hyphen or a space.

    A break is nothing at all between two letters, or beside a script that puts no space
    between words, but never between digits, since "3-5" would read as 35.
    """
    pattern = ""
    for place, character in enumerate(words):
        if character in "- ":
            pattern += f"[{re.escape(character)}{_BREAK}]"
        else:
            pattern += re.escape(character)
        beside = words[place : place + 2]
        if _TWO_LETTERS.fullmatch(beside) or (
            _BOTH_IN_WORDS.fullmatch(beside) and any(is_of(side, WITHOUT_SPACES) for side in beside)
        ):
            pattern += f"{_BREAK}?"
    return re.compile(f"(?=({pattern}))")


def on_one_line(text: str) -> str:
    """The text with a space alone between its words, and nothing where their script puts none."""
    kept: list[str] = []
    for word in _BETWEEN_WORDS.sub(" ", text).split():
        if kept and not any(is_of(side, WITHOUT_SPACES) for side in (kept[-1][-1], word[0])):
            kept.append(" ")
        kept.append(word)
    return "".join(kept)


def holds(text: str, words: str) -> bool:
    """Whether the text holds the words, whole.

    So ``Java`` is not found in ``JavaScript``, ``C`` in ``C++``, ``React`` in ``React-Native``
    or ``5M`` in ``$3.5M``. Nor is ``2019`` in ``2019-2021``: a range is one thing, and half of
    it may say what the whole does not.
    """
    padded = f"  {text}  "  # so that two characters stand on each side of whatever is found
    start = padded.find(words)
    while start != -1:
        if _stands_alone(padded, start, start + len(words)):
            return True
        start = padded.find(words, start + 1)
    return False


def _stands_alone(padded: str, start: int, end: int) -> bool:
    """Whether no word goes on past either end of what stands there."""
    begun_before = _goes_on(padded[start], padded[start - 1], padded[start - 2])
    goes_on_after = _SIGNED.match(padded, end - 1) or _goes_on(
        padded[end - 1], padded[end], padded[end + 1], unspaced=WITHOUT_SPACES_AFTER
    )
    return not begun_before and not goes_on_after


def _goes_on(
    edge: str, beside: str, beyond: str, *, unspaced: tuple[str, ...] = WITHOUT_SPACES
) -> bool:
    """Whether the word that ends in ``edge`` goes on to what is ``beside`` it, then ``beyond``.

    Next to a letter of an ``unspaced`` script nothing says so, and it is taken to have ended.
    """
    if not in_a_word(edge) or is_of(edge, unspaced) or is_of(beside, unspaced):
        return False
    if beside in ".,":
        return edge.isdigit() and beyond.isdigit()
    return in_a_word(beside) or (beside in "-&_+#" and in_a_word(beyond))


def in_a_word(character: str) -> bool:
    """Whether it is a letter, a mark upon one, or a digit."""
    return unicodedata.category(character)[0] in "LMN"


def is_money(sign: str) -> bool:
    return sign != "" and unicodedata.category(sign) == "Sc"


def is_of(character: str, scripts: tuple[str, ...]) -> bool:
    return unicodedata.name(character, "").startswith(scripts)
