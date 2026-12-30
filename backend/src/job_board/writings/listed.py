"""Whether a job has something of a kind written about it, for the lists of a person's jobs.

Read in the statement that lists them, never once a job: a list asks for all that its
page needs at once, and a document itself is read when its person opens it.
"""

from datetime import timedelta

from sqlalchemy import ColumnElement, or_

from job_board.model_runs.unfinished import being_made
from job_board.models import LeadWriting, Posting
from job_board.postings.duplicates import writings_of_job
from job_board.table_codes import WritingKind


def has_writing(person_id: int, kind: WritingKind, stale_after: timedelta) -> ColumnElement[bool]:
    """Whether the person has one about a posting's job, or is having one written.

    Over ``postings``. One that failed with none before it is none: there is nothing to
    open, and asking again is the same button.
    """
    return (
        writings_of_job(person_id, Posting.job_key)
        .where(
            LeadWriting.kind == kind,
            or_(LeadWriting.document.is_not(None), being_made(LeadWriting, stale_after)),
        )
        .correlate(Posting)
        .exists()
    )
