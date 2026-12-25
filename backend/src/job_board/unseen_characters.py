"""The characters that are drawn as nothing where they usually stand.

They are every character Unicode asks a program to ignore when it cannot show it
(its property Default_Ignorable_Code_Point), and the blank braille pattern, U+2800,
which is drawn as an empty cell. Some do show at times: a soft hyphen at the end of a
line, and a joiner or a variation selector in the shape of the emoji or the letter
beside it. So a text that is kept or shown keeps them. The set is for a comparison, where a
person would not know that the two texts differ, and for refusing a text that a person sends
with nothing to see in it. ``as_seen`` is for a stranger's text that a model reads, where they
could spell words that no person sees.

Not in it, though a person sees nothing of them either: control characters such as
U+0008 and U+007F, the marks around a note between lines, U+FFF9 to U+FFFB, and white
space. A text that must be free of those needs a check of its own.
"""

_RANGES = (
    *((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160)),
    *((0x17B4, 0x17B5), (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E)),
    *((0x2060, 0x206F), (0x2800, 0x2800), (0x3164, 0x3164), (0xFE00, 0xFE0F)),
    *((0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3)),
    *((0x1D173, 0x1D17A), (0xE0000, 0xE0FFF)),
)
UNSEEN = frozenset(chr(code) for first, last in _RANGES for code in range(first, last + 1))

# A script joins or parts its letters with the first two, and an emoji takes its form by the rest.
_NEEDED = frozenset("\u200c\u200d\ufe0e\ufe0f")
_DRAWN_AS_A_SPACE = frozenset("\u2800\u3164\uffa0")
_AS_SEEN = {
    ord(character): " " if character in _DRAWN_AS_A_SPACE else None
    for character in UNSEEN - _NEEDED
}


def as_seen(text: str) -> str:
    """The text without the characters a person does not see, and a space for those drawn as one."""
    return text.translate(_AS_SEEN)
