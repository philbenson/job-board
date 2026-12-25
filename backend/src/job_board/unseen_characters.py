"""The characters that are drawn as nothing where they usually stand.

They are every character Unicode asks a program to ignore when it cannot show it
(its property Default_Ignorable_Code_Point), and the blank braille pattern, U+2800,
which is drawn as an empty cell. Some do show at times: a soft hyphen at the end of a
line, and a joiner or a variation selector in the shape of the emoji or the letter
beside it. So a text that is kept or shown keeps them, and this set is for a comparison,
where a person would not know that the two texts differ.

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
