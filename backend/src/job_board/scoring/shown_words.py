"""The words of a posting's HTML that a browser would show the person who opens it.

A posting can hide words from the person who checks it and leave them for a model to read,
such as an order to rate it highly. So what the HTML alone hides is left out: an element that
is never drawn or has the ``hidden`` attribute, and one whose own style takes it off the page,
makes it invisible or gives its letters no size. Elements open and close here as in a browser,
which closes some by itself, so that no word after a hidden element is lost with it.

Words hidden in any other way, such as by a style sheet, in the color of the page behind them
or under something else, are read as if they were seen: the HTML alone does not tell.
"""

import re
from html.parser import HTMLParser
from typing import NamedTuple

# Elements whose contents are never words a reader sees.
_NEVER_SHOWN = frozenset({"iframe", "noscript", "object", "script", "style", "svg", "template"})
# Elements that start a new block, so the words either side stay apart.
_BLOCKS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
        "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header",
        "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th",
        "tr", "ul",
    }
)  # fmt: skip
# Elements that hold nothing and are never closed.
_EMPTY = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr",
    }
)  # fmt: skip
_CELLS = frozenset({"td", "th"})
# What closes an open paragraph by starting.
_ENDS_A_PARAGRAPH = _BLOCKS - _CELLS - {"br", "tr"}
# The open elements that one of these closes by starting, and the ones it closes none outside of.
_NEXT_TO: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "li": (frozenset({"li"}), frozenset({"ol", "ul"})),
    **dict.fromkeys(("dd", "dt"), (frozenset({"dd", "dt"}), frozenset({"dl"}))),
    **dict.fromkeys(("td", "th"), (_CELLS, frozenset({"table"}))),
    "tr": (frozenset({"tr"}), frozenset({"table"})),
}
# An element open in one of these is closed by nothing outside of it.
_APART = _CELLS | {"caption", "object", "table", "template"}
MOST_OPEN = 100  # past any real description, and a bound on the work one can ask for

# Each of these reads any text about once, however long it is, since a stranger wrote it.
_COMMENT = re.compile(r"/\*.*?(?:\*/|\Z)", re.DOTALL)
_NO_SIZE = re.compile(r"\+?(?:0+(?:\.0*)?|\.0+)(?:[a-z]+|%)?")
_A_SIZE = re.compile(r"[\d.]+(?:px|pt|pc|in|cm|mm|q|rem|vw|vh)|(?:x+-)?(?:small|large)|medium")


class _Open(NamedTuple):
    """An element that is open, and the ways in which its words are hidden, if any."""

    tag: str
    hidden: frozenset[str]


def _own_style(style: str) -> dict[str, str]:
    """Each property the style sets, in small letters, with the last value it gives it."""
    said = (part.partition(":") for part in _COMMENT.sub("", style).casefold().split(";"))
    return {name.strip(): value.partition("!")[0].strip() for name, _, value in said}


def _ways_hidden(
    tag: str, attributes: dict[str, str | None], around: frozenset[str]
) -> frozenset[str]:
    """How the words of an element are hidden, by itself or by those ``around`` it.

    An element can show its own words inside one that is invisible or whose letters have no
    size, and never inside one that is off the page.
    """
    style = _own_style(attributes.get("style") or "")
    hidden = set(around)
    if tag in _NEVER_SHOWN:
        hidden.add("off the page")
    if style.get("display", "none" if "hidden" in attributes else "") == "none":
        hidden.add("off the page")
    visibility, size = style.get("visibility"), style.get("font-size", "")
    if visibility in ("hidden", "collapse"):
        hidden.add("invisible")
    elif visibility == "visible":
        hidden.discard("invisible")
    if _NO_SIZE.fullmatch(size):
        hidden.add("no size")
    elif _A_SIZE.fullmatch(size):
        hidden.discard("no size")
    return frozenset(hidden)


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._open: list[_Open] = []

    def _hidden(self) -> frozenset[str]:
        return self._open[-1].hidden if self._open else frozenset()

    def _close(self, tags: frozenset[str], within: frozenset[str]) -> None:
        """Closes the innermost open one of ``tags`` that no open one of ``within`` stands in."""
        for place in range(len(self._open) - 1, -1, -1):
            if self._open[place].tag in tags:
                del self._open[place:]
                return
            if self._open[place].tag in within:
                return

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            self.parts.append(" ")
        if tag in _ENDS_A_PARAGRAPH:
            self._close(frozenset({"p"}), _APART)
        if tag in _NEXT_TO:
            self._close(*_NEXT_TO[tag])
        if tag not in _EMPTY and len(self._open) < MOST_OPEN:
            self._open.append(_Open(tag, _ways_hidden(tag, dict(attrs), self._hidden())))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """A slash closes nothing in HTML but an ``svg``, which is not of HTML."""
        self.handle_starttag(tag, attrs)
        if tag == "svg":
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCKS:
            self.parts.append(" ")
        if tag in _NEXT_TO:
            within = _NEXT_TO[tag][1]
        elif tag == "table":
            within = frozenset()
        else:
            within = _APART if tag in _BLOCKS | _NEVER_SHOWN else _BLOCKS
        self._close(frozenset({tag}), within)

    def handle_data(self, data: str) -> None:
        if not self._hidden():
            self.parts.append(data)


def shown_words(html: str) -> str:
    """The words a reader sees, with a space between those of two blocks."""
    words = _Words()
    words.feed(html)
    words.close()
    return "".join(words.parts)
