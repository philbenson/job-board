"""Whether what a person asked for is still being made, or its run is over and never said
how it ended.
"""

from datetime import timedelta

from sqlalchemy import ColumnElement, and_, func, not_

from job_board.models import LeadQuestion, LeadWriting

type AskedFor = type[LeadQuestion] | type[LeadWriting]


def left_by_a_dead_run(table: AskedFor, stale_after: timedelta) -> ColumnElement[bool]:
    """Whether a row was left unfinished by a run that is over, as one whose process died:
    its age says so.
    """
    return and_(table.finished_at.is_(None), table.asked_at <= func.now() - stale_after)


def being_made(table: AskedFor, stale_after: timedelta) -> ColumnElement[bool]:
    """Whether a row's run is still going."""
    return and_(table.finished_at.is_(None), not_(left_by_a_dead_run(table, stale_after)))
