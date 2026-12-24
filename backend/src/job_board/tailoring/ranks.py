"""Whether a line raises a title, rank or degree above what the person's own text makes of it.

A word of a title is read with what lowers it beside it. An assistant manager is no manager,
a degree that is expected is not held, and "reported to the director" names the title of
somebody else.
"""

import re
from collections.abc import Iterator

from job_board.tailoring.word_lists import (
    CREDENTIALS,
    DEGREES_WRITTEN_SHORT,
    LOWERED_IN_CHINESE,
    LOWERS_A_TITLE,
    NOT_HELD_YET,
    OF_SOMEBODY_ELSE,
    SAID_ANYWHERE,
    TITLE_WORDS,
)
from job_board.tailoring.wording import stretches, words_of

_SOMEBODY_ELSES = "somebody else's"
_TITLES = TITLE_WORDS | DEGREES_WRITTEN_SHORT
_HELD_LATER = CREDENTIALS | DEGREES_WRITTEN_SHORT
_TOKEN = re.compile(r"\w+|[^\w\s]")
_NOT_HELD_YET = re.compile(NOT_HELD_YET)
_OF_SOMEBODY_ELSE = re.compile(
    rf"{OF_SOMEBODY_ELSE}.*?(?=\b(?:as|at|for|in|on|to|that|where|which|while|who)\b|[^\w\s-]|$)"
)
_TO_ANOTHER = (["to", "the"], ["for", "the"], ["for", "a"], ["for", "an"])
_IN_CHINESE = re.compile(LOWERED_IN_CHINESE)


def titles_of(words: list[str]) -> list[str]:
    """The words, whole and in the parts a hyphen joins, and each of them without its ending.

    So "awards" is "award" too, and "fluently" is "fluent".
    """
    parts = [part for word in words for part in {word, *word.split("-")}]
    return [*parts, *(part.removesuffix("s").removesuffix("ly") for part in parts)]


def raises_a_title(line: str, own: str) -> bool:
    """Whether the line has a title of ``own`` without what lowers it there each time.

    Only a title in the singular is the person's: "two engineers" may be said of two junior ones.
    """
    lowered: dict[str, list[set[str]]] = {}
    for title, by in _lowered_titles(own):
        lowered.setdefault(title.removesuffix("s"), []).append(by)
    said = _lowering_words(line)
    return any(
        title in lowered and not any(by <= said for by in lowered[title])
        for title, _ in _lowered_titles(line)
    )


def _lowering_words(line: str) -> set[str]:
    line = " ".join(line.casefold().split())
    said = {part for word in words_of(line) for part in word.split("-")} & LOWERS_A_TITLE
    said.update(_NOT_HELD_YET.findall(line), (by for by, _ in _IN_CHINESE.findall(line)))
    return said | {_SOMEBODY_ELSES} if _OF_SOMEBODY_ELSE.search(line) else said


def _lowered_titles(text: str) -> Iterator[tuple[str, set[str]]]:
    """Each word of a title, and the words that lower it where it stands."""
    for stretch in stretches(text):
        stretch = re.sub(r"'s?\b|(?<=\w)-(?=\w)", " ", " ".join(stretch.casefold().split()))
        yield from ((title, {by} - {""}) for by, title in _IN_CHINESE.findall(stretch))
        elsewhere = [found.span() for found in _OF_SOMEBODY_ELSE.finditer(stretch)]
        found = list(_TOKEN.finditer(stretch))
        tokens = [token[0] for token in found]
        for at, token in enumerate(tokens):
            title = token if token in _TITLES else token.removesuffix("s")
            if title not in _TITLES:
                continue
            by = set(_before(tokens, at)) | set(_after(tokens, at))
            if title in _HELD_LATER:
                by.update(_NOT_HELD_YET.findall(stretch))
            if any(start <= found[at].start() < end for start, end in elsewhere):
                by.add(_SOMEBODY_ELSES)
            yield token, by - {title}


def _before(tokens: list[str], at: int) -> Iterator[str]:
    """The lowering words in one breath with the title, back to a mark or a small word."""
    while at > 0:
        at -= 1
        if tokens[at - 1 : at + 1] in _TO_ANOTHER and at > 1 and tokens[at - 2] in LOWERS_A_TITLE:
            yield tokens[at - 2]  # "assistant to the president"
            return
        if tokens[at] in SAID_ANYWHERE or not tokens[at].isalnum():
            return
        if tokens[at] in LOWERS_A_TITLE:
            yield tokens[at]


def _after(tokens: list[str], at: int) -> Iterator[str]:
    """Those straight after it, as in "engineer intern", or alone between two marks."""
    if tokens[at] in LOWERS_A_TITLE:
        return
    for later in range(at + 1, len(tokens)):
        beside = tokens[later - 1], *tokens[later + 1 : later + 2]
        alone = not any(map(str.isalnum, beside))
        if tokens[later] in LOWERS_A_TITLE and (later == at + 1 or alone):
            yield tokens[later]
