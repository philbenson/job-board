"""How a posting's fields are put in one text for a model: the labels, the lengths, what is cut.

A posting's description arrives as HTML. The model gets only the words a reader
sees (see ``visible_text.py``), with whitespace collapsed to single spaces.
Characters that are drawn as nothing go from every field, since they can spell
words that a model reads and a person does not see. Every field is cut, the
description at its own length and the rest at a shorter one, so one long posting
costs no more than any other.

There are two lengths for a description. A rating is made for every lead and a
question reads several, so for them the text never passes
MAX_POSTING_TEXT_CHARACTERS. A brief and a tailored resume are each asked for by
hand, about one job, so they read up to MAX_POSTING_TO_WRITE_FROM.

A description that is too long loses its middle, and a mark says where. Its
start says what the work is, and its last paragraphs are often where a posting
states the pay and the days in the office. UNREAD_PART tells a model what the mark
stands for, and is in the instructions of each one that reads a posting: without it a
model says that the posting leaves out what was only left out for it.

The workplace, the pay and the source's level tag are lines of their own only
when the source gives them, which most postings do not. "Not given" would say
that none is known, and the description often says all three. The level's label
says whose tag it is and that it may be wrong, because a source that lists
other employers' jobs tags many as senior that are not.

Some sources name no company, and the posting goes by its board's name. The
line says so, because that name is often the company's run together, and at
times not the company's at all.
"""

from job_board.postings.visible_text import shown_words
from job_board.text.unseen_characters import as_seen

# What is kept of a long description: its substance, at a bounded cost.
KEPT_FROM_THE_START = 4500
KEPT_FROM_THE_END = 1500
LEFT_OUT = "[part of the description is left out here]"
MAX_DESCRIPTION_CHARACTERS = KEPT_FROM_THE_START + len(LEFT_OUT) + 2 + KEPT_FROM_THE_END
# Four times what a rating reads. One longer than this is cut to the same two parts.
MAX_DESCRIPTION_TO_WRITE_FROM = 24_000
UNREAD_PART = (
    f'Where a posting says "{LEFT_OUT}", it goes on in a part that you were not given. '
    "Call nothing missing or not said that may stand in that part."
)
MAX_FIELD_CHARACTERS = 300  # every other field; far past any real one
NOT_GIVEN = "not given"
_LABELS = (
    "Title: ",
    "Company: ",
    "Location: ",
    "Workplace: ",
    "Pay: ",
    "Level (the source's own tag, which may be wrong): ",
    "Description: ",
)
_THE_BOARDS_NAME = " (the name of its job board)"
# The labels, six fields, the words on the company, the description and the
# line breaks between them.
MAX_POSTING_TEXT_CHARACTERS = (
    sum(map(len, _LABELS))
    + 6 * MAX_FIELD_CHARACTERS
    + len(_THE_BOARDS_NAME)
    + MAX_DESCRIPTION_CHARACTERS
    + 6
)
MAX_POSTING_TO_WRITE_FROM = (
    MAX_POSTING_TEXT_CHARACTERS - MAX_DESCRIPTION_CHARACTERS + MAX_DESCRIPTION_TO_WRITE_FROM
)


def _on_one_line(text: str) -> str:
    return " ".join(as_seen(text).split())


def plain_text(html: str, longest: int = MAX_DESCRIPTION_CHARACTERS) -> str:
    """The words of an HTML description on one line, without the middle when past ``longest``."""
    return _without_the_middle(_on_one_line(shown_words(html)), longest)


def _without_the_middle(words: str, longest: int) -> str:
    if len(words) <= longest:
        return words
    return words[:KEPT_FROM_THE_START] + f" {LEFT_OUT} " + words[-KEPT_FROM_THE_END:]


def _field(value: str | None) -> str:
    return _on_one_line(value)[:MAX_FIELD_CHARACTERS] if value else ""


def posting_text(
    *,
    title: str,
    company: str,
    location: str | None,
    content_html: str | None,
    workplace: str | None = None,
    pay_summary: str | None = None,
    source_level: str | None = None,
    company_is_the_board: bool = False,
    longest_description: int = MAX_DESCRIPTION_CHARACTERS,
) -> str:
    """The posting's fields and description, one to a line, each cut."""
    named = _field(company)
    if named and company_is_the_board:
        named += _THE_BOARDS_NAME
    values = (
        _field(title) or NOT_GIVEN,
        named or NOT_GIVEN,
        _field(location) or NOT_GIVEN,
        _field(workplace),
        _field(pay_summary),
        _field(source_level),
        (plain_text(content_html, longest_description) if content_html else "") or NOT_GIVEN,
    )
    return "\n".join(
        f"{label}{value}" for label, value in zip(_LABELS, values, strict=True) if value
    )


def cut_to_rate(text: str) -> str:
    """The text that a rating reads of a posting, from the longer one that a brief reads.

    So the HTML is read once for both, which is the slow part. The description is the last
    line, and no field holds a line break.
    """
    label = f"\n{_LABELS[-1]}"
    fields, _, description = text.partition(label)
    return fields + label + _without_the_middle(description, MAX_DESCRIPTION_CHARACTERS)
