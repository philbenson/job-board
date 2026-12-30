"""The rules a resume's text keeps, whether read from the file or saved by the person, and the
limits on the file itself.

Reading and saving share one cleaning, so that a text read from a file always passes a save
unchanged. The cleaning runs in an order that makes a second pass change nothing:

1. ``\\r\\n``, then a lone ``\\r``, become ``\\n``.
2. The refused characters go: every control except the line break and the tab, every text
   direction control, and every half of a surrogate pair. A save is refused for them.
3. The text is composed to NFC, which joins a letter and an accent that a dropped character
   had stood between. The marks past the thirtieth in a row on one letter go.
4. Spaces and tabs at the end of each line go.
5. Three or more line breaks in a row become two.
6. The whole is trimmed of whitespace and invisible format characters at its ends.

The reading's own process imports this module, so it imports nothing of the web framework, the
database or the settings, and of pydantic the core alone.
"""

import re
import unicodedata
from dataclasses import dataclass

from pydantic_core import PydanticCustomError

from job_board.table_codes import ReadState
from job_board.text.long_text import is_refused_control, unified_line_breaks
from job_board.text.short_text import DIRECTION_CONTROLS, composed, shows_something, trimmed

MAX_RESUME_BYTES = 5 * 1024 * 1024  # the table checks the same bound
MAX_RESUME_TEXT_LENGTH = 15_000  # twice a dense two-page resume; the table checks the same bound
# Each page costs the reading processor time, and a crafted file can have thousands.
MAX_RESUME_PAGES = 50
FEWEST_LETTERS = 50  # fewer are page numbers and stray marks, not a resume

# Tried from the first blank of a run alone. Tried from each, a long run inside a line
# would take the square of its length, and stop the whole service while it is read.
LINE_ENDS = re.compile(r"(?<![ \t])[ \t]+$", re.MULTILINE)
BLANK_RUNS = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class Reading:
    """What reading a file gave: text for ``found`` and ``cut``, and none otherwise."""

    state: ReadState
    text: str | None


def _is_refused(character: str) -> bool:
    return (
        is_refused_control(character)
        or unicodedata.category(character) == "Cs"
        or character in DIRECTION_CONTROLS
    )


def _laid_out(text: str) -> str:
    """Rules 3 to 5, for a text that holds no refused character."""
    return BLANK_RUNS.sub("\n\n", LINE_ENDS.sub("", composed(text)))


def _after_the_refused(text: str) -> str:
    """Rules 3 to 6, for a text that holds no refused character."""
    return trimmed(_laid_out(text))


def cleaned_page(text: str) -> str:
    """A page of a longer text as rules 1 to 5 leave it: every rule but the trim.

    Pages cleaned so and joined by line breaks, then cleaned whole, give the text that cleaning
    the pages joined raw gives: no rule reaches across a line break but the fifth, which the
    whole's cleaning applies again where pages meet. That text is never longer than the pages
    and the line breaks between them.
    """
    kept = "".join(
        character for character in unified_line_breaks(text) if not _is_refused(character)
    )
    return _laid_out(kept)


def cleaned(text: str) -> str:
    """The text as every rule above leaves it, with the refused characters dropped."""
    return trimmed(cleaned_page(text))


def checked_resume_text(text: str) -> str:
    """The text a person saves, cleaned, or the refusal of the first rule it breaks.

    Each refusal names its rule alone and quotes nothing of the text.
    """
    text = unified_line_breaks(text)
    # JSON can spell half of a surrogate pair, but no text encoding holds it, and the database
    # would refuse the text.
    if any(unicodedata.category(character) == "Cs" for character in text):
        raise PydanticCustomError("resume_text_invalid_text", "The resume text must be valid text")
    if any(is_refused_control(character) for character in text):
        raise PydanticCustomError(
            "resume_text_control_character",
            "The resume text cannot contain control characters other than line breaks and tabs",
        )
    if not DIRECTION_CONTROLS.isdisjoint(text):
        raise PydanticCustomError(
            "resume_text_direction_control",
            "The resume text cannot contain text direction controls",
        )
    shown = _after_the_refused(text)
    if not any(shows_something(character) for character in shown):
        raise PydanticCustomError("resume_text_blank", "The resume text cannot be blank")
    if len(shown) > MAX_RESUME_TEXT_LENGTH:
        raise PydanticCustomError(
            "resume_text_too_long",
            f"The resume text can be at most {MAX_RESUME_TEXT_LENGTH:,} characters",
        )
    return shown


def letters_shown(text: str) -> int:
    """How many letters a person sees in the text: a few, such as a filler, are drawn as nothing."""
    return sum(character.isalpha() and shows_something(character) for character in text)


def reading_of(text: str, *, pages_unread: bool = False) -> Reading:
    """What a cleaned text read from a file gives.

    Over the cap, it keeps the first ``MAX_RESUME_TEXT_LENGTH`` characters, cleaned again so
    that the cut ends trimmed. A file with pages left unread is cut too, its text kept whole.
    Letters are counted in what is kept, so that whatever text a reading gives can be saved.
    """
    too_long = len(text) > MAX_RESUME_TEXT_LENGTH
    kept = cleaned(text[:MAX_RESUME_TEXT_LENGTH]) if too_long else text
    if letters_shown(kept) < FEWEST_LETTERS:
        return Reading("none_found", None)
    return Reading("cut" if too_long or pages_unread else "found", kept)
