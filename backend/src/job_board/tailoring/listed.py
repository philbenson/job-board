"""Whether a job has a tailored resume, for the lists that show a person's jobs."""

from sqlalchemy import ColumnElement

from job_board.listed_writings import has_writing
from job_board.tailoring.limits import STALE_AFTER
from job_board.writing_kinds import WritingKind

RESUME: WritingKind = "resume"


def has_resume(person_id: int) -> ColumnElement[bool]:
    """Whether the person has one cut for a posting's job, or is having one written."""
    return has_writing(person_id, RESUME, STALE_AFTER)
