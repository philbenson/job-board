"""What the page shows of an answer: the model's words, and the leads it names.

Invariant: whatever a lead in an answer shows came from the database, and only a lead that
a tool of the same run gave, or the job the question is about, is shown. The model names
one by a marker holding its id, ``[lead 123]``. Any other words in brackets that open with
"lead" and hold a number are dropped with no trace of them, and those with no number stay.
An address the model writes stays words, which nothing makes a link of.

Invariant: the parts are kept as the page shows them, so an answer reads the same after a
posting changes or closes.
"""

import re
from collections.abc import Mapping

from pydantic import BaseModel

from job_board.leads.listing import Lead
from job_board.table_codes import OWN
from job_board.text.written_by_models import keepable

_ID = r"[0-9]+"
# Ids one after another, as a model writes several in one marker.
_IDS = rf"[\s#:]*(?:ids?[\s#:]*)?{_ID}(?:\s*(?:,|;|&|and)\s*(?:leads?\s*)?\#?{_ID})*"
# A marker to its closing bracket, whatever it holds beside a number, or one never closed,
# to the end of its ids. The spaces before it go with a marker that is dropped. They are
# tried from the first of them alone: tried from each, a long run would take the square of
# its length, and stop the whole service meanwhile.
_IN_BRACKETS = r"[^\[\]\n]*"
_MARKER = re.compile(
    r"(?<![ \t])(?P<before>[ \t]*)\[\s*leads?\b"
    rf"(?:(?P<inside>(?={_IN_BRACKETS}\d){_IN_BRACKETS})\]|(?P<unclosed>{_IDS}))",
    re.IGNORECASE,
)
_MOST_DIGITS = 19  # as many as the largest id the database can hold


# Invariant: a lead in a kept answer (``LeadQuestion.answer``) is read back as this model
# however old it is. A new field takes a default, and a field or one of its values goes
# only with a migration of the kept ones.
class NamedLead(BaseModel):
    """What the page shows of a lead that a question or its answer names: in an
    answer, as it was when the answer was written.
    """

    posting_id: int
    title: str
    company: str
    url: str
    source: str  # where the posting was read, such as "jobicy", which asks to be named beside it


def named_lead(lead: Lead) -> NamedLead:
    return NamedLead(
        posting_id=lead.posting_id,
        title=lead.title,
        company=lead.company,
        # An answer is kept, and would outlive an address that they took back or corrected.
        url="" if lead.source == OWN else lead.url,
        source=lead.source,
    )


class TextPart(BaseModel):
    text: str


class LeadPart(BaseModel):
    lead: NamedLead


type AnswerPart = TextPart | LeadPart


def _named(marker: re.Match[str], given: Mapping[int, NamedLead]) -> list[NamedLead]:
    ids = re.match(_IDS, marker["inside"] or marker["unclosed"] or "", re.IGNORECASE)
    written = re.findall(_ID, ids[0]) if ids else []
    numbers = [int(digits) for digits in written if len(digits) <= _MOST_DIGITS]
    return [given[number] for number in numbers if number in given]


def answer_parts(text: str, given: Mapping[int, NamedLead]) -> list[AnswerPart]:
    """The reply's text as parts, naming only leads in ``given``; none when nothing is left."""
    parts: list[AnswerPart] = []
    words = ""

    def close_words() -> None:
        nonlocal words
        if words:
            parts.append(TextPart(text=words))
        words = ""

    kept = keepable(text)
    end = 0
    for marker in _MARKER.finditer(kept):
        words += kept[end : marker.start()]
        end = marker.end()
        for index, lead in enumerate(_named(marker, given)):
            words += ", " if index else marker["before"]
            close_words()
            parts.append(LeadPart(lead=lead))
    words += kept[end:]
    close_words()
    return _trimmed(parts)


def _trimmed(parts: list[AnswerPart]) -> list[AnswerPart]:
    if parts and isinstance(first := parts[0], TextPart):
        first.text = first.text.lstrip()
    if parts and isinstance(last := parts[-1], TextPart):
        last.text = last.text.rstrip()
    return [part for part in parts if isinstance(part, LeadPart) or part.text]
