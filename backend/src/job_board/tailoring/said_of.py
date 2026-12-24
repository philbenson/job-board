"""What the person's own text holds back, and whether a line says it outright.

"Helped build the import service" does not say that they built it, and "learning Rust" does
not say that they know it. What follows such a word, up to the end of its sentence, may be
said again only with one of these words beside it, or not at all.
"""

import re
from collections.abc import Iterator

from job_board.tailoring.word_lists import HOLDS_BACK, is_a_form_of_a_verb
from job_board.tailoring.wording import stems_of, stretches, words_of

_HOLDS_BACK = re.compile(HOLDS_BACK, re.I)
_AND = re.compile(r"\b(?:and|then) (?=(\w+))")


def says_outright(line: str, own: str) -> bool:
    """Whether the line says what its source holds back, with no word that holds it back.

    Any of them stands for another: "Supported" for "Helped". What the source says outright in
    another place as well is not held back.
    """
    if _HOLDS_BACK.search(line):
        return False
    said, held_back = "", ""
    for before, after in _parted(own):
        said += f" {before}"
        held_back += f" {after}"
    held = stems_of(words_of(held_back.casefold())) - stems_of(words_of(said.casefold()))
    return not held.isdisjoint(stems_of(words_of(line.casefold())))


def _parted(text: str) -> Iterator[tuple[str, str]]:
    """What the text says outright, and what it holds back, sentence by sentence."""
    for stretch in stretches(text):
        found = _HOLDS_BACK.search(stretch)
        if found is None:
            yield stretch, ""
            continue
        end = _next_claim(stretch, found.end())
        yield stretch[: found.start()] + " " + stretch[end:], stretch[found.end() : end]


def _next_claim(stretch: str, start: int) -> int:
    """Where the sentence goes on to another thing done: "helped the team and wrote its guide"."""
    for found in _AND.finditer(stretch, start):
        verb = found[1].casefold()
        if is_a_form_of_a_verb(verb) and not verb.endswith("ing"):
            return found.start()
    return len(stretch)
