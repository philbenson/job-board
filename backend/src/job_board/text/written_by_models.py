"""The words a model wrote, as they can be kept and shown."""

import unicodedata

from job_board.resumes.text_rules import is_refused_control, unified_line_breaks
from job_board.text.unseen_characters import without_hidden


def keepable(text: str) -> str:
    """The text without what the database cannot hold, what breaks how a line shows, or is hidden.

    Hidden words would be kept, and copied to an employer, with the person none the wiser. All
    of it is taken out and not refused: the answer has been paid for.
    """
    kept = "".join(
        character
        for character in unified_line_breaks(text)
        if not is_refused_control(character)
        and unicodedata.category(character) != "Cs"  # half of a surrogate pair is no character
    )
    return without_hidden(kept)
