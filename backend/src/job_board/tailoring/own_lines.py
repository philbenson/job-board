"""The lines of a person's resume, numbered, which every line of a tailored one rests on."""

import re
import textwrap
from collections.abc import Sequence

LONGEST_LINE = 300  # so that "from your resume" shows a few lines to read, not a page
LONGEST_SENTENCE = 1_000  # past which it is no sentence, and slow to hold a line to
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|(?<=[\u3002\uff01\uff1f\uff1b])")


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
