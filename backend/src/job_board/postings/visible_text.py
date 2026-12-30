"""The words of a posting's HTML that a browser would show the person who opens it.

A posting can hide words from the person who checks it and leave them for a model to read,
such as an order to rate it highly. Some ways of hiding are looked for, and no others:

- an element that a browser never draws, such as a ``template`` or a closed ``dialog``;
- the ``hidden`` attribute;
- an element's own ``display: none``, its ``visibility``, and a ``font-size`` of nothing.

Words hidden in any other way are read as if they were seen: by a style sheet, by another
style, such as a place off the page or the color of what is behind them, or by an element
inside MOST_OPEN others. So is what this module does not understand, since a word read too
many costs less than a posting read in part.

Elements open and close here as in a browser, which closes some by itself, so that the words
after a hidden element are not lost with it, though its end tag or those in it are left out.
Wrongly nested tags are read only nearly as a browser would.
"""

import re
from html.parser import HTMLParser
from typing import NamedTuple

# Elements that are never drawn, or drawn as something else than the words in them.
_NEVER_SHOWN = frozenset(
    {
        "audio", "canvas", "datalist", "iframe", "noembed", "noframes", "noscript", "object",
        "rp", "script", "style", "svg", "template", "title", "video",
    }
)  # fmt: skip
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
# Elements that start a new block, so the words either side stay apart.
_BLOCKS = _HEADINGS | {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "header", "hr", "li", "main", "nav", "ol", "p",
    "pre", "section", "table", "td", "th", "tr", "ul",
}  # fmt: skip
# Elements that hold nothing and are never closed, and tags that open nothing in a description.
_NOT_OPENED = frozenset(
    {
        "area", "base", "basefont", "bgsound", "body", "br", "col", "embed", "frame",
        "frameset", "head", "hr", "html", "image", "img", "input", "keygen", "link", "meta",
        "param", "source", "track", "wbr",
    }
)  # fmt: skip

_CELLS = frozenset({"td", "th"})
_ROW_GROUPS = frozenset({"tbody", "tfoot", "thead"})
_IN_THE_TABLE = frozenset({"table"})
# What each part of a table stands in: by starting it closes all that is open inside of that.
# Outside of a table it opens nothing.
_PART_STANDS_IN = {
    **dict.fromkeys(_ROW_GROUPS | {"caption", "colgroup"}, _IN_THE_TABLE),
    "tr": _IN_THE_TABLE | _ROW_GROUPS,
    **dict.fromkeys(_CELLS, _IN_THE_TABLE | _ROW_GROUPS | {"tr"}),
}
# Words right in one of these are drawn before the table.
_HOLDS_NO_WORDS = _IN_THE_TABLE | _ROW_GROUPS | {"colgroup", "tr"}
_LISTS = frozenset({"ol", "ul"})
# An element open in one of these is closed by nothing outside of it.
_APART = _CELLS | {"applet", "caption", "marquee", "object", "table", "template"}
# Elements that the end tag of an element of no block, such as a ``span``, does not reach past.
_FIRM = (_BLOCKS - {"br", "hr"}) | _APART | _ROW_GROUPS | {
    "button", "center", "colgroup", "details", "dialog", "dir", "fieldset", "form", "hgroup",
    "iframe", "listing", "menu", "noembed", "noframes", "noscript", "script", "search",
    "select", "style", "summary", "textarea", "title", "xmp",
}  # fmt: skip
# Elements of no block whose end tag does reach past one, and out of it.
_REACHING = frozenset(
    {
        "a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small", "strike", "strong",
        "svg", "math", "tt", "u",
    }
)  # fmt: skip
# Elements that hold plain text, or a document of its own: their end tag closes all that is in them.
_SEALED = frozenset(
    {"iframe", "noembed", "noframes", "noscript", "script", "style", "template", "title"}
)

# What closes an open paragraph by starting, and the elements that it closes none outside of.
_ENDS_A_PARAGRAPH = (_BLOCKS - _CELLS - {"br", "tr"}) | {
    "center", "details", "dialog", "dir", "fieldset", "form", "hgroup", "listing", "menu",
    "search", "summary", "xmp",
}  # fmt: skip
_AROUND_A_PARAGRAPH = _APART | {"button"}
# The open elements that one of these closes by starting, and the ones it closes none outside of.
_NEXT_TO: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "a": (frozenset({"a"}), _APART),
    "button": (frozenset({"button"}), _APART),
    "li": (frozenset({"li"}), _APART | _LISTS),
    "optgroup": (frozenset({"optgroup", "option"}), _FIRM),
    "option": (frozenset({"option"}), _FIRM),
    **dict.fromkeys(("dd", "dt"), (frozenset({"dd", "dt"}), _APART | {"dl"})),
    **dict.fromkeys(_HEADINGS, (_HEADINGS, _FIRM)),
    **dict.fromkeys(("rb", "rp", "rt", "rtc"), (frozenset({"rb", "rp", "rt"}), _FIRM)),
}

_DRAWINGS = frozenset({"math", "svg"})
# What leaves an open drawing by starting, unless it stands in a part that holds HTML.
_LEAVES_A_DRAWING = _HEADINGS | {
    "b", "big", "blockquote", "br", "center", "code", "dd", "div", "dl", "dt", "em", "embed",
    "hr", "i", "img", "li", "listing", "menu", "meta", "nobr", "ol", "p", "pre", "ruby", "s",
    "small", "span", "strike", "strong", "sub", "sup", "table", "tt", "u", "ul", "var",
}  # fmt: skip
_HTML_IN_A_DRAWING = frozenset({"desc", "foreignobject", "title"})
MOST_OPEN = 100  # past any real description, and a bound on the work one can ask for

# A stranger wrote the style, so each of these reads one of any length about once.
# Comments, quoted text and what is in brackets, where a semicolon ends nothing. Each runs to
# the end where it is never closed, a last backslash included. A quote whose text could fail to
# end would have the rest read again from every quote after it: the square of the length.
_SET_ASIDE = re.compile(
    r"""/\*.*?(?:\*/|\Z)|"(?:[^"\\]|\\.)*(?:"|\\?\Z)|'(?:[^'\\]|\\.)*(?:'|\\?\Z)|\([^)]*(?:\)|\Z)""",
    re.DOTALL,
)
_RELATIVE = r"(?:em|ex|ch|ic|cap|lh|%)"  # to the size around it
_NO_SIZE = re.compile(rf"\+?(?:0+(?:\.0+)?|\.0+)(?:{_RELATIVE}|r?em|p[xtc]|in|[cm]m|q|v[wh])?")
_AS_AROUND = re.compile(rf"[\d.+e-]+{_RELATIVE}|inherit|unset|smaller|larger")
# Elements whose words a browser gives a size of their own.
_OF_THEIR_OWN_SIZE = frozenset({"button", "select", "textarea"})
_A_SIZE = "a size"  # any that is neither nothing nor a multiple of the one around it


class _Open(NamedTuple):
    """An element that is open, and the ways in which its words are hidden, if any."""

    tag: str
    hidden: frozenset[str]


def _own_style(style: str) -> dict[str, str]:
    """Each property the style sets, in small letters, with the value that holds."""
    values: dict[str, str] = {}
    important = set()
    for part in _SET_ASIDE.sub(" ", style).casefold().split(";"):
        name, _, said = part.partition(":")
        value, _, mark = said.partition("!")
        name, value, mark = name.strip(), value.strip(), mark.strip()
        if name == "font":
            name, value = "font-size", value if value == "inherit" else _A_SIZE
        if not value or (name in important and mark != "important"):
            continue
        if mark == "important":
            important.add(name)
        values[name] = value if mark in ("", "important") else said
    return values


def _ways_hidden(
    tag: str, attributes: dict[str, str | None], around: frozenset[str]
) -> frozenset[str]:
    """How the words of an element are hidden, by itself or by those ``around`` it.

    An element can show its own words inside one that is invisible or whose letters have no
    size, and never inside one that is off the page. A value that is not known here shows them.
    """
    style = _own_style(attributes.get("style") or "")
    hidden = set(around)
    if tag in _NEVER_SHOWN:
        hidden.add("off the page")
    closed = "hidden" in attributes or (tag == "dialog" and "open" not in attributes)
    if style.get("display", "none" if closed else "") == "none":
        hidden.add("off the page")
    visibility = style.get("visibility", "inherit")
    if visibility in ("hidden", "collapse"):
        hidden.add("invisible")
    elif visibility not in ("inherit", "unset"):
        hidden.discard("invisible")
    sized = tag in _OF_THEIR_OWN_SIZE or (tag == "font" and "size" in attributes)
    size = style.get("font-size", _A_SIZE if sized else "inherit")
    if _NO_SIZE.fullmatch(size):
        hidden.add("no size")
    elif not _AS_AROUND.fullmatch(size):
        hidden.discard("no size")
    return frozenset(hidden)


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._open: list[_Open] = []

    def _hidden(self) -> frozenset[str]:
        """How words are hidden that come next."""
        for element in reversed(self._open):
            if element.tag not in _HOLDS_NO_WORDS:
                return element.hidden
        return frozenset()

    def _is_open(self, tags: frozenset[str]) -> bool:
        return any(element.tag in tags for element in self._open)

    def _close(self, tags: frozenset[str], within: frozenset[str]) -> bool:
        """Closes the innermost open one of ``tags`` that no open one of ``within`` stands in."""
        for place in range(len(self._open) - 1, -1, -1):
            if self._open[place].tag in tags:
                del self._open[place:]
                return True
            if self._open[place].tag in within:
                break
        return False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            self.parts.append(" ")
        if tag in _LEAVES_A_DRAWING:
            while self._close(_DRAWINGS, _HTML_IN_A_DRAWING):
                pass
        if tag in _ENDS_A_PARAGRAPH:
            self._close(frozenset({"p"}), _AROUND_A_PARAGRAPH)
        if tag in _NEXT_TO:
            self._close(*_NEXT_TO[tag])
        around = self._hidden()
        if tag in _PART_STANDS_IN:
            if not self._is_open(_IN_THE_TABLE):
                return
            while self._open[-1].tag not in _PART_STANDS_IN[tag]:
                self._open.pop()
            around = self._open[-1].hidden
        if tag not in _NOT_OPENED and len(self._open) < MOST_OPEN:
            # Of an attribute given twice the first one holds.
            hidden = _ways_hidden(tag, dict(reversed(attrs)), around)
            self._open.append(_Open(tag, hidden))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """A slash closes nothing in HTML, but it does in a drawing, which is not of HTML."""
        self.handle_starttag(tag, attrs)
        if self._is_open(_DRAWINGS):
            self._close(frozenset({tag}), frozenset())

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCKS:
            self.parts.append(" ")
        tags = _HEADINGS if tag in _HEADINGS else frozenset({tag})
        self._close(tags, _limit(tag))

    def handle_data(self, data: str) -> None:
        if not self._hidden():
            self.parts.append(data)


def _limit(tag: str) -> frozenset[str]:
    """The open elements that an end tag closes nothing outside of."""
    if tag in _SEALED or tag == "table":
        return frozenset()
    if tag in _PART_STANDS_IN:
        return _IN_THE_TABLE
    if tag == "li":
        return _APART | _LISTS
    if tag == "p":
        return _AROUND_A_PARAGRAPH
    return _APART if tag in _FIRM | _REACHING else _FIRM


def shown_words(html: str) -> str:
    """The words a reader sees, with a space between those of two blocks."""
    words = _Words()
    words.feed(html)
    words.close()
    return "".join(words.parts)
