"""Whether a line raises a title, rank or degree above what the person's own text makes of it.

A word of a title is read with what lowers it beside it. An assistant manager is no manager,
a degree that is expected is not held, and "reported to the director" names the title of
somebody else.
"""

import re
from collections.abc import Iterator

from job_board.tailoring.word_forms import stretches, words_of
from job_board.tailoring.word_lists import (
    A_DEGREE_LIKE_A_PLURAL,
    CREDENTIALS,
    DEGREES_WRITTEN_SHORT,
    LOWERED_IN_CHINESE,
    LOWERS_A_TITLE,
    MS_BUT_NO_DEGREE,
    NOT_HELD_YET,
    OF_SOMEBODY_ELSE,
    SAID_ANYWHERE,
    TITLE_WORDS,
)

# Each title of a text, in the singular, and what lowers it: a set of words for each place it
# stands in, with the same one kept once.
type Lowered = dict[str, set[frozenset[str]]]

_NONE: frozenset[str] = frozenset()
_SOMEBODY_ELSES = "somebody else's"
_TITLES = TITLE_WORDS | DEGREES_WRITTEN_SHORT
_HELD_LATER = CREDENTIALS | DEGREES_WRITTEN_SHORT
_TOKEN = re.compile(r"\w+|[^\w\s]")
_MS_BUT_NO_DEGREE = re.compile(MS_BUT_NO_DEGREE)
_A_DEGREE_LIKE_A_PLURAL = re.compile(A_DEGREE_LIKE_A_PLURAL)
_NOT_HELD_YET = re.compile(NOT_HELD_YET)
_OF_SOMEBODY_ELSE = re.compile(
    rf"{OF_SOMEBODY_ELSE}.*?(?=\b(?:as|at|for|in|on|to|that|where|which|while|who)\b|[^\w\s-]|$)"
)
_TO_ANOTHER = (["to", "the"], ["for", "the"], ["for", "a"], ["for", "an"])
_IN_CHINESE = re.compile(LOWERED_IN_CHINESE)


def titles_of(words: list[str]) -> list[str]:
    """The words, whole and in the parts a hyphen joins, and each of them without its ending:
    "awards" is "award" too, and "fluently" is "fluent".
    """
    parts = [part for word in words for part in {word, *word.split("-")}]
    return [*parts, *(part.removesuffix("s").removesuffix("ly") for part in parts)]


def raises_a_title(line: str, lowered: Lowered) -> bool:
    """Whether the line raises a title of its source: one that stands lowered in every place
    there, and in the line without the words that lower it in any of those places.

    Only a title in the singular is the person's: "two engineers" may be said of two junior ones.
    """
    said = _lowering_words(line)
    return any(
        title in lowered and not any(by <= said for by in lowered[title])
        for title, _ in _titles_in_place(line)
    )


def lowered_titles(own: str) -> Lowered:
    """Each title of the person's own text, with the words that lower it wherever it stands."""
    lowered: Lowered = {}
    for title, by in _titles_in_place(own):
        lowered.setdefault(_in_the_singular(title), set()).add(by)
    return lowered


def _in_the_singular(word: str) -> str:
    """The word without the "s" of a plural. The one of "MS" and "BS" is their own."""
    return word if word in _TITLES else word.removesuffix("s")


def _lowering_words(line: str) -> set[str]:
    line = " ".join(line.casefold().split())
    said = {part for word in words_of(line) for part in word.split("-")} & LOWERS_A_TITLE
    said.update(_NOT_HELD_YET.findall(line), (by for by, _ in _IN_CHINESE.findall(line)))
    return said | {_SOMEBODY_ELSES} if _OF_SOMEBODY_ELSE.search(line) else said


def _titles_in_place(text: str) -> Iterator[tuple[str, frozenset[str]]]:
    """Each word of a title, and the words that lower it where it stands."""
    for stretch in stretches(_MS_BUT_NO_DEGREE.sub("", text)):
        stretch = re.sub(r"'s?\b|(?<=\w)-(?=\w)", " ", " ".join(stretch.casefold().split()))
        stretch = _A_DEGREE_LIKE_A_PLURAL.sub(r"\1", stretch)
        yield from ((title, frozenset({by} - {""})) for by, title in _IN_CHINESE.findall(stretch))
        found = list(_TOKEN.finditer(stretch))
        tokens = [token[0] for token in found]
        before, after = _before_each(tokens), _after_each(tokens)
        not_held_yet = frozenset(_NOT_HELD_YET.findall(stretch))
        elsewhere = {
            at for span in _OF_SOMEBODY_ELSE.finditer(stretch) for at in range(*span.span())
        }
        for at, token in enumerate(tokens):
            title = _in_the_singular(token)
            if title not in _TITLES:
                continue
            by = before[at] | after[at]
            if title in _HELD_LATER:
                by |= not_held_yet
            if found[at].start() in elsewhere:
                by |= {_SOMEBODY_ELSES}
            yield token, by - {title}


# Each of these goes over the tokens once for all the titles among them: a line may be hundreds
# of titles long, and one reading for each title would take a minute over a whole reply.
def _before_each(tokens: list[str]) -> list[frozenset[str]]:
    """For each token, the lowering words in one breath with it, back to a mark or a small word."""
    before, said = [_NONE], _NONE
    for at, token in enumerate(tokens):
        if at > 1 and tokens[at - 1 : at + 1] in _TO_ANOTHER and tokens[at - 2] in LOWERS_A_TITLE:
            said = frozenset({tokens[at - 2]})  # "assistant to the president"
        elif token in SAID_ANYWHERE or not token.isalnum():
            said = _NONE
        else:
            said |= {token} & LOWERS_A_TITLE
        before.append(said)
    return before


def _after_each(tokens: list[str]) -> list[frozenset[str]]:
    """The lowering words straight after each, as in "engineer intern", and those further on that
    stand alone between two marks, as in "engineer (remote, intern)".
    """
    after = [_NONE] * len(tokens)
    alone = _NONE
    for at in range(len(tokens) - 1, 0, -1):
        lowers = {tokens[at]} & LOWERS_A_TITLE
        if not any(map(str.isalnum, (tokens[at - 1], *tokens[at + 1 : at + 2]))):
            alone |= lowers
        if tokens[at - 1] not in LOWERS_A_TITLE:
            after[at - 1] = alone | lowers
    return after
