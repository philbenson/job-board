"""Whether a job has a brief, for the lists that show a person's jobs.

Read in the statement that lists them, never once a job: a list asks for every brief of
its page at once, and a brief itself is read when its person opens it.
"""

from sqlalchemy import ColumnElement, or_

from job_board.briefs.limits import STALE_AFTER
from job_board.duplicates import writings_of_job
from job_board.models import LeadWriting, Posting
from job_board.on_request.unfinished import being_made
from job_board.writing_kinds import WritingKind

BRIEF: WritingKind = "brief"


def has_brief(person_id: int) -> ColumnElement[bool]:
    """Whether the person has one about a posting's job, or is having one written.

    Over ``postings``. One that failed with none before it is no brief: there is nothing
    to open, and asking again is the same button.
    """
    return (
        writings_of_job(person_id, Posting.job_key)
        .where(
            LeadWriting.kind == BRIEF,
            or_(LeadWriting.document.is_not(None), being_made(LeadWriting, STALE_AFTER)),
        )
        .correlate(Posting)
        .exists()
    )
