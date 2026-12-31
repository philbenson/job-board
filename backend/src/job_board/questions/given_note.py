"""What a question's model is given of what a person wrote beside a job: their note, their
reason for passing on it and their updates.

The addresses in these are not for the model. The fields of a note that hold one are left out
by name, and one written in the words, wherever they stand, is taken out where its beginning
tells it from the words.
"""

import re
from typing import Any

from job_board.job_notes.note import JobNote
from job_board.text.unseen_characters import as_seen

# An address is known by its scheme or by "www.". One written with neither stays, since a note says
# "Node.js/React" far more often. An address ends at the first letter that is not a plain English
# one, since the next sentence can follow with no space, as in Chinese. A browser copies such a
# letter in an address as "%" and digits. The signs that close a sentence are left to it.
_ADDRESS = re.compile(
    r"""(?:https?:|[a-z][a-z0-9+.-]{0,19}://|(?<![a-z0-9])www\.)[!-~]+(?<![].,;:!?'")}>])""",
    re.IGNORECASE,
)


def given_words(words: str) -> str:
    """The person's words as they see them, since they may have copied some from an employer,
    but for each address that ``_ADDRESS`` can tell.
    """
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
