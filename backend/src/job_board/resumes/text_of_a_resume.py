"""The text of a resume as a field of a request's body, refused where it breaks one of its rules.

The rules are in ``job_board.resumes.text_rules``. The process that reads a file loads that module,
and may not load pydantic, so this stands apart from it.
"""

from typing import Annotated

from job_board.resumes.text_rules import MAX_RESUME_TEXT_LENGTH, checked_resume_text
from job_board.text.length_limits import LONGEST_TAKEN, Published

TextOfAResume = Annotated[
    str, Published(checked_resume_text, LONGEST_TAKEN, MAX_RESUME_TEXT_LENGTH)
]
