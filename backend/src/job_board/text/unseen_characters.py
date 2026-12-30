"""The characters that are drawn as nothing where they usually stand.

They are every character Unicode asks a program to ignore when it cannot show it
(its property Default_Ignorable_Code_Point), and the blank braille pattern, U+2800.
Some do show at times: a soft hyphen at the end of a line, and a joiner or a variation
selector in the shape of the emoji or the letter beside it. So a text of the person's own
keeps them.

In the words of anyone else they could spell something that no person sees. ``as_seen`` is
for a stranger's text that a model reads, and ``without_hidden`` for a model's text that a
person is shown, and may copy and send on.

Not in the set, though a person sees nothing of them either: control characters such as
U+0008 and U+007F, the marks around a note between lines, U+FFF9 to U+FFFB, and white
space. A text that must be free of those needs a check of its own.
"""

import re
import unicodedata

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


_IN_SET = "".join(f"{chr(first)}-{chr(last)}" for first, last in _RANGES)
_SHOWN = rf"[^\x00-\x7f{_IN_SET}]"  # outside ASCII, whose letters are never joined
# The ranges of the signs that are drawn as text or as a picture, as the character after says.
# U+2060 to U+206F and U+2800 are left out: nothing is seen of those to take a form.
_OF_TWO_FORMS = (
    "[\u00a9\u00ae\u203c-\u205f\u2070-\u27ff\u2801-\u303d\u3297\u3299\U0001f000-\U0001faff]"
)
_ENGLAND, _SCOTLAND, _WALES = (
    "".join(chr(0xE0000 + ord(letter)) for letter in region)
    for region in ("gbeng", "gbsct", "gbwls")
)
# ``gives_a_side`` is a mark that sets which side the sign beside it is drawn on.
_HIDDEN_OR_NOT = re.compile(
    rf"""
    (?P<gives_a_form>
        (?<=\U0001f3f4)(?:{_ENGLAND}|{_SCOTLAND}|{_WALES})\U000e007f  # their flags, on a black one
        | (?:(?<={_SHOWN})|(?<={_OF_TWO_FORMS}\ufe0f))[\u200c\u200d](?={_SHOWN})
        | (?<={_OF_TWO_FORMS})[\ufe0e\ufe0f]
        | (?<=[0-9\#*])\ufe0f(?=\u20e3)  # a key with a digit on it
    )
    | (?P<gives_a_side>(?<![{_IN_SET}])[\u200e\u200f\u061c](?![{_IN_SET}]))
    | (?P<blank>[{"".join(sorted(_DRAWN_AS_A_SPACE))}])
    | [{_IN_SET}\ufff9-\ufffb]
    """,
    re.X,
)


def without_hidden(text: str) -> str:
    """The text without any character that shows nothing and gives nothing beside it its form.

    What stays after each that is shown is one such character, or two where a sign has its form
    and then a joiner, and the letters of a flag. So no word can be spelled in them within a
    line of ordinary ones. A Chinese character loses the mark that picks one of its drawings,
    and shows in its usual one: there are 240 of those marks, so one after each character could
    spell a sentence. A mark that sets which side the sign beside it is drawn on, as in "C++"
    within a line of Hebrew, stays only in a text with a letter that is written from right to
    left.
    """
    has_two_sides = any(
        letter.isalpha() and unicodedata.bidirectional(letter) in ("R", "AL") for letter in text
    )

    def kept(found: re.Match[str]) -> str:
        if found["gives_a_side"] and has_two_sides:
            return found[0]
        return found["gives_a_form"] or (" " if found["blank"] else "")

    return _HIDDEN_OR_NOT.sub(kept, text)


def as_seen(text: str) -> str:
    """The text without what a person does not see, and with a space for each that is drawn as one.

    The four of ``_NEEDED`` stay wherever they stand, so words could still be spelled in those.
    ``without_hidden`` keeps them only where they give something its form.
    """
    return text.translate(_AS_SEEN)
