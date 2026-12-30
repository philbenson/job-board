"""A block's tags written so that plain matching misses them, and text read as a model might."""

import unicodedata
from collections.abc import Iterator

import pytest

# Characters drawn as nothing, or as a blank or a box, that a board's HTML entities or a
# saved profile can carry.
HIDDEN = {
    "zero-width-space": "\u200b",
    "soft-hyphen": "\u00ad",
    "word-joiner": "\u2060",
    "byte-order-mark": "\ufeff",
    "variation-selector": "\ufe0f",
    "grapheme-joiner": "\u034f",
    "hangul-filler": "\u3164",
    "blank-braille": "\u2800",
    "supplementary-variation-selector": "\U000e0100",
    "private-use": "\ue000",
}

# What a writer of JSON puts as an escape, a backslash and what follows it, which leaves no white
# space to read past.
ESCAPED_IN_JSON = ["\n", "\r", "\t", "\f", "\b", "\v", "\x1f"]


def fullwidth(text: str) -> str:
    return "".join(chr(ord(character) + 0xFEE0) for character in text)


def hidden_tags(*names: str) -> Iterator[object]:
    for name in names:
        for slash in ("", "/"):
            side = "closing" if slash else "opening"
            for kind, mark in HIDDEN.items():
                tag = f"<{slash}{name[:3]}{mark}{name[3:]}>"
                yield pytest.param(tag, id=f"{side}-{name}-{kind}")
            # Upper case as well as hidden, so case is read past the hiding too.
            upper = f"<{slash}{name[:3].upper()}{HIDDEN['zero-width-space']}{name[3:].upper()}>"
            yield pytest.param(upper, id=f"{side}-{name}-upper-case-zero-width-space")
            yield pytest.param(f"\uff1c{slash}{name}\uff1e", id=f"{side}-{name}-fullwidth-brackets")
            yield pytest.param(f"<{slash}{fullwidth(name)}>", id=f"{side}-{name}-fullwidth-letters")


def as_a_model_might_read(text: str) -> str:
    """``text`` without what could hide a tag, and with fullwidth forms made plain."""
    shown = text.translate(dict.fromkeys(map(ord, HIDDEN.values())))
    return unicodedata.normalize("NFKC", shown)
