"""Whether a job has a brief, for the lists that show a person's jobs."""

from sqlalchemy import ColumnElement

from job_board.briefs.limits import STALE_AFTER
from job_board.listed_writings import has_writing
from job_board.writing_kinds import WritingKind

BRIEF: WritingKind = "brief"


def has_brief(person_id: int) -> ColumnElement[bool]:
    """Whether the person has one about a posting's job, or is having one written."""
    return has_writing(person_id, BRIEF, STALE_AFTER)
