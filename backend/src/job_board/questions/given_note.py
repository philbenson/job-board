"""What a question's model is given of the note that a person keeps beside a job.

The addresses in a note are not for the model. The fields that hold one are left out by name,
and one written in the words, wherever they stand, is taken out by ``given_words`` where its
beginning tells it from the words.
"""

from typing import Any

from job_board.job_notes.note import JobNote
from job_board.text.addresses_left_out import given_words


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
