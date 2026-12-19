"""The text of one posting as the model reads it.

A posting's description arrives as HTML. The model gets its words only: tags
gone, entities decoded, scripts and styles dropped with their contents, and
whitespace collapsed to single spaces. Every field is cut, the description at
its own length and the rest at a shorter one, so the whole text never passes
MAX_POSTING_TEXT_CHARACTERS and one long posting costs no more than any other.

A description that is too long loses its middle, and a mark says where. Its
start says what the work is, and its last paragraphs are often where a posting
states the pay and the days in the office.

The workplace, the pay and the source's level tag are lines of their own only
when the source gives them, which most postings do not. "Not given" would say
that none is known, and the description often says all three. The level's label
says whose tag it is and that it may be wrong, because a source that lists
other employers' jobs tags many as senior that are not.

Some sources name no company, and the posting goes by its board's name. The
line says so, because that name is often the company's run together, and at
times not the company's at all.
"""

from html.parser import HTMLParser

# What is kept of a long description: its substance, at a bounded cost.
KEPT_FROM_THE_START = 4500
KEPT_FROM_THE_END = 1500
_LEFT_OUT = " [part of the description is left out here] "
MAX_DESCRIPTION_CHARACTERS = KEPT_FROM_THE_START + len(_LEFT_OUT) + KEPT_FROM_THE_END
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

# Elements whose contents are never words a reader sees.
_HIDDEN = frozenset({"script", "style", "template", "noscript"})
# Elements that start a new block, so the words either side stay apart.
_BLOCKS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
        "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header",
        "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th",
        "tr", "ul",
    }
)  # fmt: skip


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN:
            self._hidden_depth += 1
        elif tag in _BLOCKS:
            self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN:
            self._hidden_depth = max(0, self._hidden_depth - 1)
        elif tag in _BLOCKS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth:
            self.parts.append(data)


def plain_text(html: str) -> str:
    """The words of an HTML description on one line, without the middle when it is too long."""
    words = _Words()
    words.feed(html)
    words.close()
    text = " ".join("".join(words.parts).split())
    if len(text) <= MAX_DESCRIPTION_CHARACTERS:
        return text
    return text[:KEPT_FROM_THE_START] + _LEFT_OUT + text[-KEPT_FROM_THE_END:]


def _field(value: str | None) -> str:
    return " ".join(value.split())[:MAX_FIELD_CHARACTERS] if value else ""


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
        (plain_text(content_html) if content_html else "") or NOT_GIVEN,
    )
    return "\n".join(
        f"{label}{value}" for label, value in zip(_LABELS, values, strict=True) if value
    )
