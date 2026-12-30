"""The rules of a text over several lines, such as an answer to the interviewer, or a question.

They are those of a short text (``job_board.text.short_text``), but that tabs and line
breaks stay, each break as ``\\n``. A refusal quotes nothing of the text.

A resume's text has a check of its own, ``checked_resume_text`` in
``job_board/resumes/text_rules.py``, so a rule for any text over several lines goes in
both. The process that reads a resume's file loads this module, which therefore imports
nothing of the web framework, the database or the settings.
"""

import unicodedata
from collections.abc import Callable

from pydantic_core import PydanticCustomError

from job_board.text.short_text import DIRECTION_CONTROLS, composed, shows_something, trimmed


def unified_line_breaks(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def is_refused_control(character: str) -> bool:
    # Category Cc is the C0 and C1 controls and DEL, which break how a line shows.
    return unicodedata.category(character) == "Cc" and character not in "\n\t"


def checked_writing(noun: str, max_length: int) -> Callable[[str], str]:
    """``noun`` names the kind of writing in one word with its article, "an answer": the word goes
    into the errors' codes as it stands.
    """
    kind = noun.split(" ", 1)[1]
    named = noun[0].upper() + noun[1:]

    def check(text: str) -> str:
        shown = composed(trimmed(unified_line_breaks(text)))
        # Half of a surrogate pair: JSON can spell one, but the database could not store it.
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
