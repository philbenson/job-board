"""The rules of a text over several lines, such as an answer to the interviewer, or a question.

The text is trimmed, composed to NFC with at most thirty marks in a row, must
show something and has a cap, as a profile value does. ``\\r\\n`` and a lone
``\\r`` become ``\\n``; line breaks and tabs stay; every other control character,
every text direction control and every half of a surrogate pair is refused. Each
refusal names its rule alone and quotes nothing of the text.

A resume's text keeps the same rules for its line breaks and controls, and more
of its own, in a check of its own: ``checked_resume_text`` in
``job_board/resumes/text_rules.py``. So a rule for any text over several lines
goes in both. The process that reads a resume's file loads this module, which
therefore imports nothing of the web framework, the database or the settings.
"""

import unicodedata
from collections.abc import Callable

from pydantic_core import PydanticCustomError

from job_board.text.short_text import DIRECTION_CONTROLS, composed, shows_something, trimmed


def unified_line_breaks(text: str) -> str:
    """The text with ``\\r\\n``, then a lone ``\\r``, made ``\\n``."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def is_refused_control(character: str) -> bool:
    """True for a control a text of several lines refuses: any but the line break and the tab."""
    # Category Cc is the C0 and C1 controls and DEL. Line breaks and tabs lay
    # out a text; the rest break how a line shows.
    return unicodedata.category(character) == "Cc" and character not in "\n\t"


def checked_writing(noun: str, max_length: int) -> Callable[[str], str]:
    """The check for one kind of writing: ``noun`` names it with its article, "an answer"."""
    kind = noun.split(" ", 1)[1]  # without its article
    named = noun[0].upper() + noun[1:]

    def check(text: str) -> str:
        """The text as it is stored, or the refusal of the first rule it breaks."""
        shown = composed(trimmed(unified_line_breaks(text)))
        # Half of a surrogate pair is no character at all: JSON can spell one, but
        # no text encoding holds it, and the database could not store the text.
        if any(unicodedata.category(character) == "Cs" for character in shown):
            raise PydanticCustomError(f"{kind}_invalid_text", f"{named} must be valid text")
        if not any(shows_something(character) for character in shown):
            raise PydanticCustomError(f"{kind}_blank", f"{named} cannot be blank")
        if len(shown) > max_length:
            raise PydanticCustomError(
                f"{kind}_too_long", f"{named} can be at most {max_length} characters"
            )
        if any(is_refused_control(character) for character in shown):
            raise PydanticCustomError(
                f"{kind}_control_character",
                f"{named} cannot contain control characters other than line breaks and tabs",
            )
        if not DIRECTION_CONTROLS.isdisjoint(shown):
            raise PydanticCustomError(
                f"{kind}_direction_control", f"{named} cannot contain text direction controls"
            )
        return shown

    return check
