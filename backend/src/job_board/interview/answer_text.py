"""The rules of what a person writes to a model: an answer to the interviewer, or a question.

Either is the profile's kind of text over several lines: it is trimmed,
composed to NFC with at most thirty marks in a row, must show something and
has a cap, as a profile value does, and it keeps a resume text's line rules.
``\\r\\n`` and a lone ``\\r`` become ``\\n``; line breaks and tabs stay; every
other control character, every text direction control and every half of a
surrogate pair is refused. Each refusal names its rule alone and quotes nothing
of the text.
"""

import unicodedata
from collections.abc import Callable

from pydantic_core import PydanticCustomError

from job_board.resumes.text_rules import is_refused_control, unified_line_breaks
from job_board.text.short_text import DIRECTION_CONTROLS, composed, shows_something, trimmed

# Room for an answer that covers several sections at once, and a bound on what
# one answer adds to every later request of the interview. It counts the
# answer as stored, after its line endings change.
MAX_ANSWER_LENGTH = 4000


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


checked_answer = checked_writing("an answer", MAX_ANSWER_LENGTH)
