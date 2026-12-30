"""What the person's own text denies or holds back, and whether a line says it outright.

"No experience with Rust" does not say that they know it, nor does "learning Rust", and
"helped build the import service" does not say that they built it. What follows such a word,
up to the end of its sentence or to the next thing done, may be said again only with one of
its kind, or not at all. In the line, a no has to stand before what it denies, or after its
label, as in "Rust: none". A word that holds a claim back is looked for anywhere in it, so
"Built the import service and supported customers" passes for "Helped build the import
service". That is let by on purpose: a stricter reading would refuse honest lines too, which
was judged worse, since the page asks the person to read each line against their own.

"Support for customers" and "served 70 customers" say no more than "helped 70 customers". They
hold back less, so they stand for it only in a line that opens so and tells of nothing else
(``_says_as_little``). A design that was helped with may still become "support for the design",
which is meant.
"""

import re
from collections.abc import Iterator

from job_board.tailoring.word_forms import shares, stems_of, stretches, words_of
from job_board.tailoring.word_lists import (
    EXPERIENCE,
    GIVES_SUPPORT,
    HOLDS_BACK,
    HOLDS_BACK_HELP,
    JOINS_TWO,
    NEGATION,
    NO_EXPERIENCE,
    is_verb_form,
)

_NEGATION = re.compile(NEGATION, re.I)
# "A codebase that had none" says it of what came before, and "none with Rust" of what follows.
_NO = re.compile(rf"(?!none\b(?! (?:for|in|of|with)\b))(?:{NEGATION})", re.I)
# "Rust: no experience", "Rust - none": said of what stands before the mark, up to the next.
# Looked for from the start of a label alone, since from each character of a long line it
# would take the square of the line's length.
_NO_AFTER_A_LABEL = re.compile(
    rf"(?<![^,;:|\n])([^,;:|\n]+)(?::| -) *(?:{NO_EXPERIENCE})[^,;|\n]*", re.I
)
_EXPERIENCE = re.compile(EXPERIENCE, re.I)
_HOLDS_BACK = re.compile(HOLDS_BACK, re.I)
_HOLDS_BACK_HELP = re.compile(HOLDS_BACK_HELP, re.I)
_GIVES_SUPPORT = re.compile(GIVES_SUPPORT, re.I)
# A mark, a stop or a dash with a word after it, as in "support for customers; design".
_GOES_ON = re.compile(r"(?:[^\w\s'./&+-]|\.\s|\s-|-\s)(?=.*\w)")
_SO_MANY = re.compile(r"\s*(\d\S* \w+)")  # "70 customers"
_WORD_OR_JOIN = re.compile(r"(?<=\s)[&+](?=\s)|/|[^\W_]+")
_AND = re.compile(r"\b(?:and|then) (?=(\w+))")


def says_a_no(text: str) -> bool:
    return _NEGATION.search(text) is not None


def says_a_no_otherwise(line: str, own: str) -> bool:
    """Whether the line says a no that its source does not, or says outright what that denies.

    So a no may be left out with what it is said of, and never moved to another thing.
    """
    if says_a_no(line) and not says_a_no(own):
        return True
    denied = " ".join(_denied(own)).casefold()
    stems = stems_of(words_of(denied))
    outright = " ".join(_said_outright(line.casefold(), stems))
    return any(shares(word, stems, denied) for word in words_of(outright))


def _denied(own: str) -> Iterator[str]:
    """What the text says no of: Rust in "no experience with Rust" and in "Rust: none"."""
    for stretch in stretches(own):
        yield from _NO_AFTER_A_LABEL.findall(stretch)
        after = _NO.split(_NO_AFTER_A_LABEL.sub("", stretch), maxsplit=1)[1:]
        for of in after:
            rest = _EXPERIENCE.sub("", of)
            yield rest if words_of(rest) else of


def _said_outright(line: str, denied: set[str]) -> Iterator[str]:
    """What the line says outside of its own noes. One to something that the source does not deny
    ends at the next comma.
    """
    for stretch in stretches(line):
        stretch = _NO_AFTER_A_LABEL.sub("", stretch)
        found = _NO.search(stretch)
        if found is None:
            yield stretch
            continue
        yield stretch[: found.start()]
        first, _, rest = stretch[found.end() :].partition(",")
        if stems_of(words_of(first)).isdisjoint(denied):
            yield rest


def says_outright(line: str, own: str) -> bool:
    """Whether the line says what its source holds back, with no word that holds it back.

    Any of them stands for another: "Supported" for "Helped". What the source says outright in
    another place as well is not held back, nor is what was helped or supported, in a line that
    tells of support given and of nothing else done.
    """
    if _HOLDS_BACK.search(line):
        return False
    support = _only_support(line)
    said, held_back = "", ""
    for before, by, after in _parted(own):
        said += f" {before}"
        if support and _HOLDS_BACK_HELP.match(by) and _says_as_little(support, after):
            said += f" {after}"
        else:
            held_back += f" {after}"
    held = stems_of(words_of(held_back.casefold())) - stems_of(words_of(said.casefold()))
    return not held.isdisjoint(stems_of(words_of(line.casefold())))


def _only_support(line: str) -> re.Match[str] | None:
    """The opening of a line that gives support, if neither a mark nor a verb goes on from it."""
    opening = _GIVES_SUPPORT.match(line)
    if opening is None:
        return None
    rest = line[opening.end() :]
    if _GOES_ON.search(rest) or any(is_verb_form(word.casefold()) for word in words_of(rest)):
        return None
    return opening


def _says_as_little(support: re.Match[str], held_back: str) -> bool:
    """Whether the line that opens so tells of no more than this, which its source helped with.

    As many of the same were served as were helped, and nothing was done for them: "helped cook
    70 meals" is not "served 70 meals", and "served the army" gives a post. And two things the
    line joins were joined in the source.
    """
    rest = support.string[support.end() :]
    if support[0].casefold().endswith("served"):
        served, helped = _SO_MANY.match(rest), _SO_MANY.match(held_back)
        if served is None or helped is None or served[1] != helped[1]:
            return False
    return _joined_pairs(rest) <= _joined_pairs(held_back)


def _joined_pairs(text: str) -> set[tuple[str, str]]:
    """The two words beside each one that joins: Windows and macOS in "on Windows and macOS"."""
    words = [word.casefold() for word in _WORD_OR_JOIN.findall(text)]
    words = [word for word in words if word not in ("a", "an", "the")]
    return {
        (before, after)
        for before, word, after in zip(["", *words], words, [*words[1:], ""], strict=False)
        if word in JOINS_TWO
    }


def _parted(text: str) -> Iterator[tuple[str, str, str]]:
    """What the text says outright, what holds the rest back, and that, sentence by sentence."""
    for stretch in stretches(text):
        found = _HOLDS_BACK.search(stretch)
        if found is None:
            yield stretch, "", ""
            continue
        end = _next_claim(stretch, found.end())
        outright = stretch[: found.start()] + " " + stretch[end:]
        yield outright, found[0], stretch[found.end() : end]


def _next_claim(stretch: str, start: int) -> int:
    """Where the sentence goes on to another thing done: "helped the team and wrote its guide"."""
    for found in _AND.finditer(stretch, start):
        verb = found[1].casefold()
        # "Helped with testing and writing" goes on with the help.
        if is_verb_form(verb) and not verb.endswith("ing"):
            return found.start()
    return len(stretch)
