"""What is written about each job of a list: the leads', and the marked jobs'."""

from datetime import timedelta

from sqlalchemy import Label

from job_board.briefs import limits as briefs
from job_board.table_codes import WritingKind
from job_board.tailoring import limits as tailoring
from job_board.writings.listed import has_writing

# How long one of each kind may be unfinished before the lists take it for stopped. The lists
# ask about the kinds that stand here, and no other.
STALE_AFTER: dict[WritingKind, timedelta] = {
    "brief": briefs.STALE_AFTER,
    "resume": tailoring.STALE_AFTER,
}


def has_each_writing(person_id: int) -> list[Label[bool]]:
    """Whether the person has one of each kind about a posting's job, or is having one written.

    Over ``postings``. Each is named as the answers name it: ``has_brief``.
    """
    return [
        has_writing(person_id, kind, stale_after).label(f"has_{kind}")
        for kind, stale_after in STALE_AFTER.items()
    ]
