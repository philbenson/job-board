"""The lines of a person's resume, numbered, which every line of a tailored one rests on."""

import re
import textwrap
from collections.abc import Sequence

from job_board.tailoring.word_lists import separate

LONGEST_LINE = 300  # so that "from your resume" shows a few lines to read, not a page
LONGEST_SENTENCE = 1_000  # past which it is no sentence, and slow to hold a line to
MOST_LINES_ADDED = 5  # on each side of a line, in a resume that has no marks and no full stops
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|(?<=[\u3002\uff01\uff1f\uff1b])")
_ENDS = re.compile(r"[.!?;:\u3002\uff01\uff1f\uff1b\uff1a][^\w\s]*$")
_MARK_OF_A_LIST = re.compile(r"[-*\u2022\u25aa\u25cf\u25e6]|[^\w\s]\s|o\s|\d{1,2}[.)]\s")
_WORDS_WITH_MORE_TO_COME = separate("""
    a an the this these their our its my & and or but nor as than that which who whose while when
    of to in on at by for from with without within into onto over under between across through
    during about against per via including
""")
_HAS_MORE_TO_COME = re.compile(
    r"[,\uff0c\u3001\-\u00ad\u2010-\u2015]$|(?:^|\s)(?:"
    + "|".join(map(re.escape, _WORDS_WITH_MORE_TO_COME))
    + ")$",
    re.I,
)
_SHORTEST_THAT_IS_FULL = 30  # characters, so that a heading or a name is not taken for a full line
_BEGINS_AN_ADDRESS = re.compile(r"\S*(?:@|://|\.\w)")


def own_lines(text: str) -> list[str]:
    """The lines of the text that say something, the first of them line 1.

    A paragraph on one long line is parted at the ends of its sentences. No word is left
    out, and a sentence stays whole unless it goes on past all reason.
    """
    lines: list[str] = []
    for line in filter(None, map(str.strip, text.splitlines())):
        lines.extend([line] if len(line) <= LONGEST_LINE else _in_sentences(line))
    return lines


def _in_sentences(line: str) -> list[str]:
    parts: list[str] = []
    for sentence in (
        part
        for whole in _SENTENCE_END.split(line)
        for part in textwrap.wrap(whole, LONGEST_SENTENCE, break_on_hyphens=False)
    ):
        if parts and len(parts[-1]) + 1 + len(sentence) <= LONGEST_LINE:
            parts[-1] = f"{parts[-1]} {sentence}"
        else:
            parts.append(sentence)
    return parts


def text_of(lines: Sequence[str], numbers: Sequence[int]) -> str:
    """The lines of these numbers, as they stand in the resume.

    An empty line parts two that do not follow one another, so that a word broken over the
    end of one is joined to the line it goes on in, and to no other.
    """
    text = ""
    before = 0
    for number in sorted(set(numbers)):
        if before:
            text += "\n" if number == before + 1 else "\n\n"
        text += lines[number - 1]
        before = number
    return text


def whole_sentences(lines: Sequence[str], numbers: Sequence[int]) -> list[int]:
    """The numbers, with those of the lines beside them that the same sentences run over.

    The text of a PDF has a line for each one drawn, so half a sentence can stand alone in a
    line, without the "helped" or the "not" of the other half. This finds the rest by how the
    lines begin and end, which can take in a line too many or miss one. It is for showing a
    person all there is to compare with, and refuses nothing.
    """
    found = set(numbers)
    for number in numbers:
        first = last = number
        while number - first < MOST_LINES_ADDED and _goes_on(lines, first - 1):
            first -= 1
            if _SENTENCE_END.search(lines[first - 1]):
                break
        while last - number < MOST_LINES_ADDED and _goes_on(lines, last):
            last += 1
            if _SENTENCE_END.search(lines[last - 1]):
                break
        found.update(range(first, last + 1))
    return sorted(found)


def _goes_on(lines: Sequence[str], number: int) -> bool:
    """Whether the sentence that this line ends in goes on in the next one."""
    if not 1 <= number < len(lines):
        return False
    line, following = lines[number - 1], lines[number]
    if _MARK_OF_A_LIST.match(following):
        return False
    if _HAS_MORE_TO_COME.search(line):
        return True
    return (
        len(line) >= _SHORTEST_THAT_IS_FULL
        and not _ENDS.search(line)
        and following[0].islower()
        and not _BEGINS_AN_ADDRESS.match(following)
    )
