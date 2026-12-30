"""A tailored resume as it is kept and shown: a model's draft, once each line was checked.

Invariant: a line that is not marked as the person's own words passed the check
(``job_board.tailoring.added_facts``) against the lines of their resume that it names, one
to three of them, all of which are there. A heading is one of their own or a plain one,
and what tells how to reach them is copied whole, by its number.

A sentence of the resume may run over several of its lines, and the model may name only one.
The rest of the sentence is then shown with it, as the source of the line or in its place,
so that the person sees a "helped" that stands in the half that was not named. The check
does not read that rest, since it would then refuse honest lines too.

A line that was refused is never dropped in silence, nor sent back to the model to be
written again, which the person would pay for. The lines it names stand in its place, word
for word and marked, each once however many refused lines name it. A line that names none
of theirs has nothing to stand for it, and is left out. Both are counted, so that the page
can say so.

What the check cannot catch in a line it cannot catch between two either: a line that is
true of one job may stand under the heading of another.

The numbered lines are kept beside the result, so that what is shown as the person's own
is what the line was held to, whatever becomes of their resume.

Invariant: all of it as plain text is no longer than a resume's text may be, their own
words included, so that whatever is shown can be changed and saved.
"""

from collections.abc import Sequence

from pydantic import BaseModel, Field

from job_board.model_runs.replies import line_in
from job_board.model_runs.run_errors import EmptyReply
from job_board.resumes.text_rules import MAX_RESUME_TEXT_LENGTH
from job_board.tailoring.added_facts import Source, added_fact
from job_board.tailoring.draft import MOST_SOURCES
from job_board.tailoring.headings import INSTEAD, heading_in
from job_board.tailoring.languages import is_in_english
from job_board.tailoring.own_lines import LONGEST_SENTENCE, text_of, whole_sentences

LONGEST_TAILORED_LINE = LONGEST_SENTENCE  # as long as the longest of their own may be
MAX_CHARACTERS = MAX_RESUME_TEXT_LENGTH  # of all of it as text: it is a resume, cut or ordered
MAX_LINES = 200  # that are read: some four pages, past which nobody would check them one by one
MAX_SECTIONS = 30  # a heading for each job of a long life, and the rest of the headings
MAX_CONTACT_LINES = 10


class TailoredLine(BaseModel):
    """One line, and what of the person's own it came from."""

    text: str = Field(
        description="The line. Their own words may be several, one under another, as in the resume."
    )
    rests_on: list[int] = Field(
        description="The numbers of their lines, from 1, in order: "
        "those it was written from, and the rest of a sentence that runs over several."
    )
    own_words: bool = Field(
        description="Whether it is their own, word for word, in the place of one that did not "
        "pass the check."
    )


class TailoredSection(BaseModel):
    """Lines under one heading, which is one of the person's own or a plain one."""

    heading: str
    lines: list[TailoredLine]


class Tailored(BaseModel):
    """A person's resume, cut, ordered and reworded for one job."""

    source: list[str] = Field(description="The lines of the resume it was written from.")
    contact: list[int] = Field(
        description="The numbers of the lines that stand first, copied whole: their name, and "
        "how to reach them."
    )
    sections: list[TailoredSection]
    replaced: int = Field(
        description="How many lines did not pass the check, so that their own words stand there."
    )
    left_out: int = Field(
        description="How many things written were left out: they named no line of the resume, "
        "held nothing, or came after the most that is kept."
    )
    headings_replaced: int = Field(
        description=f'How many headings were neither theirs nor plain ones, and read "{INSTEAD}".'
    )


def _listed(sent: object, name: str) -> list[object]:
    listed = sent.get(name) if isinstance(sent, dict) else None
    return listed if isinstance(listed, list) else []


class _Reading:
    """One draft on its way to be kept, with what was counted of it so far."""

    def __init__(self, own: Sequence[str]) -> None:
        self.own = own
        self.in_english = is_in_english(own)
        self.replaced = self.left_out = self.headings_replaced = 0
        self._lines_read = self._characters = 0
        self._own_words_shown: set[int] = set()
        self._sources: dict[tuple[int, ...], Source] = {}

    def _numbers(self, sent: list[object]) -> list[int]:
        """Those that are the number of a line. JSON's ``true`` is none, though Python's is 1."""
        return [
            number
            for number in sent
            if isinstance(number, int)
            and not isinstance(number, bool)
            and 1 <= number <= len(self.own)
        ]

    def contact(self, sent: list[object]) -> list[int]:
        numbers = self._numbers(sent)
        different = list(dict.fromkeys(numbers))
        kept = different[:MAX_CONTACT_LINES]
        self.left_out += len(sent) - len(numbers) + len(different) - len(kept)
        self._characters += sum(len(self.own[number - 1]) + 1 for number in kept)
        return kept

    def sections(self, sent: list[object]) -> list[TailoredSection]:
        kept: list[TailoredSection] = []
        for section in sent:
            lines = _listed(section, "lines")
            if not lines or len(kept) == MAX_SECTIONS:
                self.left_out += len(lines) or 1
                continue
            sent_heading = section.get("heading") if isinstance(section, dict) else None
            heading = heading_in(sent_heading, self.own)
            above = len(heading or INSTEAD) + 2  # its own end, and the empty line over it
            self._characters += above
            read = [line for item in lines if (line := self._line(item)) is not None]
            if read:
                self.headings_replaced += heading is None
                kept.append(TailoredSection(heading=heading or INSTEAD, lines=read))
            else:
                self._characters -= above
        return kept

    def _fits(self, text: str) -> bool:
        """Whether there is room for the text on a line of its own, which it then takes."""
        characters = self._characters + len(text) + 1
        if characters > MAX_CHARACTERS:
            return False
        self._characters = characters
        return True

    def _line(self, sent: object) -> TailoredLine | None:
        """What stands for one line that was sent, or None, once it is counted why nothing does."""
        named = _listed(sent, "rests_on")
        numbers = self._numbers(named)
        if not numbers or self._lines_read == MAX_LINES:
            self.left_out += 1
            return None
        self._lines_read += 1
        rests_on = sorted(set(numbers))
        text = sent.get("text") if isinstance(sent, dict) else None
        line = line_in(text, longest=LONGEST_TAILORED_LINE)
        if (
            line is None
            or len(numbers) != len(named)
            or len(rests_on) > MOST_SOURCES
            or added_fact(line, self._source(rests_on), in_english=self.in_english) is not None
        ):
            return self._in_their_own_words(rests_on)
        if not self._fits(line):
            self.left_out += 1
            return None
        return TailoredLine(
            text=line, rests_on=whole_sentences(self.own, rests_on), own_words=False
        )

    def _source(self, rests_on: list[int]) -> Source:
        """The lines of these numbers, read once however many of the reply's rest on them."""
        numbers = tuple(rests_on)
        if numbers not in self._sources:
            self._sources[numbers] = Source(text_of(self.own, rests_on))
        return self._sources[numbers]

    def _in_their_own_words(self, rests_on: list[int]) -> TailoredLine | None:
        whole = whole_sentences(self.own, rests_on)
        not_yet = [number for number in whole if number not in self._own_words_shown]
        words = "\n".join(self.own[number - 1] for number in not_yet)
        if not_yet and not self._fits(words):
            self.left_out += 1
            return None
        self.replaced += 1
        self._own_words_shown.update(not_yet)
        return TailoredLine(text=words, rests_on=not_yet, own_words=True) if not_yet else None


def tailored(sent: object, own: Sequence[str]) -> Tailored:
    """What is kept of a reply, held to the lines of the resume; raises if that is no line."""
    reading = _Reading(own)
    contact = reading.contact(_listed(sent, "contact"))
    sections = reading.sections(_listed(sent, "sections"))
    if not sections:
        raise EmptyReply
    return Tailored(
        source=list(own),
        contact=contact,
        sections=sections,
        replaced=reading.replaced,
        left_out=reading.left_out,
        headings_replaced=reading.headings_replaced,
    )


def as_text(written: Tailored) -> str:
    """The whole of it as plain text, in the order it is shown."""
    contact = [written.source[number - 1] for number in written.contact]
    blocks = [contact] if contact else []
    for section in written.sections:
        blocks.append([section.heading, *(line.text for line in section.lines)])
    return "\n\n".join("\n".join(block) for block in blocks)
