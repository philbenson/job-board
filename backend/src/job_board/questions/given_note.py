"""What a question's model is given of the note that a person keeps beside a job.

Invariant: no web address is given, since one that a person gave is for them alone. The fields
that hold one are left out by name, and one written in the words is taken out of them, whichever
field they stand in.
"""

import re
from typing import Any

from job_board.job_notes.note import JobNote
from job_board.text.unseen_characters import as_seen

# To the next white space, however it goes on. An address is known by its scheme or by "www.",
# so one written with neither stays, as "example.com" does.
_ADDRESS = re.compile(r"(?:https?:|[a-z][a-z0-9+.-]{0,19}://|\bwww\.)\S+", re.IGNORECASE)


def given_words(words: str) -> str:
    """Words of a note as the person sees them. Some may be an employer's, copied into it."""
    return _ADDRESS.sub("(web address left out)", as_seen(words))


def given_note(note: JobNote) -> dict[str, Any]:
    """Every part that they filled in, by its own name. Empty for a note that says nothing."""
    filled = note.model_dump(
        mode="json",
        exclude={"workplace_rating": {"url"}, "further_links": {"__all__": {"url"}}},
        exclude_none=True,
    )
    return {name: _given(part) for name, part in filled.items()}


def _given(part: Any) -> Any:
    match part:
        case str():
            return given_words(part)
        case list():
            return [_given(each) for each in part]
        case dict():
            return {name: _given(each) for name, each in part.items()}
        case _:
            return part
