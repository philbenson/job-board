"""The rules of every short text a person types, and of a list of them: in the
profile, a search or a note.

A text is trimmed, then composed to NFC, and every rule measures that form: an accented
letter counts as one character however it was typed. A list drops its repeats, keeping the
first spelling, and its cap counts what is left. A refusal quotes nothing of what was
sent, and the person reads its message as given.
"""

import io
import re
import unicodedata
from collections.abc import Callable, Hashable

from pydantic_core import PydanticCustomError

from job_board.text.unseen_characters import UNSEEN

# A list may carry this many times its cap, counted before any item is checked, so a huge
# list is refused at once. Repeats are dropped later, so it is well above the cap.
SENT_TIMES_CAP = 10

# The embeddings, overrides and isolates, which reverse or reorder how the rest of a line shows.
DIRECTION_CONTROLS = frozenset(map(chr, [*range(0x202A, 0x202F), *range(0x2066, 0x206A)]))

# The flags of England, Scotland and Wales are a black flag, the region's code in tag
# characters, and a tag that ends it. Tags are format characters, which are otherwise trimmed.
_BLACK_FLAG = "\U0001f3f4"
_REGION_IN_TAGS = re.compile("[\U000e0020-\U000e007e]+\U000e007f")

# The most that the Stream-Safe Text Format allows, in Annex 15 of the Unicode Standard: far
# more than any language writes on one letter.
MOST_MARKS_IN_A_ROW = 30


def sent_limit(cap: int) -> int:
    return SENT_TIMES_CAP * cap


def may_be_stored_alone(character: str) -> bool:
    """Whether a stored text of this character alone is still read.

    Looser than ``shows_something``, since texts were taken by this rule at first: a
    character that ``shows_something`` alone refuses must not make a stored profile unreadable.
    """
    # Format characters (Cf: zero-width spaces, joiners) and combining marks
    # (Mn) show nothing on their own.
    return not character.isspace() and unicodedata.category(character) not in {"Cf", "Mn"}


def shows_something(character: str) -> bool:
    """Whether a text that a person sends may be of this character alone."""
    # The marks that enclose a letter (Me) show nothing without one. Some characters of
    # ``UNSEEN`` are letters or symbols by their category.
    return (
        may_be_stored_alone(character)
        and character not in UNSEEN
        and unicodedata.category(character) != "Me"
    )


def _trims_away(character: str) -> bool:
    # Direction controls stay, to be refused: dropping one would change how the rest of the
    # text shows. Marks (Mn) stay too: a variation selector, U+FE0F, ends many emoji.
    return character.isspace() or (
        unicodedata.category(character) == "Cf" and character not in DIRECTION_CONTROLS
    )


def trimmed(text: str) -> str:
    """The text without what shows nothing at its ends, but with a flag spelled in tags whole."""
    start, end = 0, len(text)
    while start < end and _trims_away(text[start]):
        start += 1
    while end > start and _trims_away(text[end - 1]):
        end -= 1
    if text[start:end].endswith(_BLACK_FLAG):
        region = _REGION_IN_TAGS.match(text, end)
        if region is not None:
            end = region.end()
    return text[start:end]


def composed(text: str) -> str:
    """The text in its composed form (NFC), without the marks past the thirtieth in a row.

    A second pass changes nothing. The time it takes grows with the text's length alone.
    """
    # Composing puts the marks of a run in order, in a time that grows with the square of the
    # run, so the bound comes first. It counts the marks as composing takes them apart, since
    # one character can be two marks, or a letter with its marks. A list would hold
    # some seventy bytes for each part that is not ASCII, and this holds a few.
    kept = io.StringIO()
    keep = kept.write
    in_a_row = 0
    for character in text:
        for part in unicodedata.normalize("NFD", character):
            in_a_row = in_a_row + 1 if unicodedata.combining(part) else 0
            if in_a_row <= MOST_MARKS_IN_A_ROW:
                keep(part)
    return unicodedata.normalize("NFC", kept.getvalue())


def _kind(words: str) -> str:
    return words.replace(" ", "_").replace("-", "_")


def checked_text(noun: str, max_length: int, *, stored: bool = False) -> Callable[[str], str]:
    """``noun`` names the kind of text with its article, "a skill".

    A ``stored`` text is held to the looser rules that texts were taken by at first: of what
    shows something, and of any number of marks in a row.
    """
    shows = may_be_stored_alone if stored else shows_something
    kind = _kind(noun.split(" ", 1)[1])
    named = noun[0].upper() + noun[1:]

    def check(text: str) -> str:
        shown = trimmed(text)
        # A stored text keeps every mark: without the last ones it could be left with nothing
        # that shows, and be refused.
        shown = unicodedata.normalize("NFC", shown) if stored else composed(shown)
        # Half of a surrogate pair: JSON can spell one, but the database would refuse it.
        if any(unicodedata.category(character) == "Cs" for character in shown):
            raise PydanticCustomError(f"{kind}_invalid_text", f"{named} must be valid text")
        if not any(shows(character) for character in shown):
            raise PydanticCustomError(f"{kind}_blank", f"{named} cannot be blank")
        if len(shown) > max_length:
            raise PydanticCustomError(
                f"{kind}_too_long", f"{named} can be at most {max_length} characters"
            )
        # Tabs, line breaks, nulls and the like, which break how a line of text shows.
        if any(unicodedata.category(character) == "Cc" for character in shown):
            raise PydanticCustomError(
                f"{kind}_control_character", f"{named} cannot contain control characters"
            )
        # Other format characters stay: a zero-width joiner binds an emoji sequence.
        if not DIRECTION_CONTROLS.isdisjoint(shown):
            raise PydanticCustomError(
                f"{kind}_direction_control", f"{named} cannot contain text direction controls"
            )
        return shown

    return check


def none_if_blank(check: Callable[[str], str]) -> Callable[[str], str | None]:
    """For a text that need not be there: one that shows nothing is none, and is not refused."""

    def checked(text: str) -> str | None:
        return check(text) if any(map(shows_something, text)) else None

    return checked


def fold(text: str) -> str:
    """The key two texts share when they differ only in case or composition."""
    # Composed last, since folding case can decompose a composed letter.
    return unicodedata.normalize("NFC", text.casefold())


def distinct_and_capped[Item](
    plural: str, cap: int, key: Callable[[Item], Hashable]
) -> Callable[[list[Item]], list[Item]]:
    def check(items: list[Item]) -> list[Item]:
        seen: set[Hashable] = set()
        distinct: list[Item] = []
        for item in items:
            folded = key(item)
            if folded not in seen:
                seen.add(folded)
                distinct.append(item)
        if len(distinct) > cap:
            raise PydanticCustomError(
                f"{_kind(plural)}_too_many",
                f"You can list at most {cap} {plural}",
            )
        return distinct

    return check
