"""The words a model wrote, as they can be kept and shown."""

import unicodedata

from job_board.profile_rules import DIRECTION_CONTROLS
from job_board.resumes.text_rules import is_refused_control, unified_line_breaks


def keepable(text: str) -> str:
    """The text without what the database cannot hold or what breaks how a line shows.

    Taken out and not refused: the answer has been paid for.
    """
    return "".join(
        character
        for character in unified_line_breaks(text)
        if not is_refused_control(character)
        and character not in DIRECTION_CONTROLS
        and unicodedata.category(character) != "Cs"  # half of a surrogate pair is no character
    )
