"""The order that marks are listed in, the latest first."""

from sqlalchemy import Date, cast, func

from job_board.models import LeadMark
from job_board.text.days import FIRST_TO_START_A_DAY

# By the day it happened where they gave one, else by the latest day that the click fell on
# anywhere. In UTC, a click early in a day in Asia could come below a mark of the day before.
LATEST_MARK_FIRST = (
    func.coalesce(
        LeadMark.happened_on,
        cast(func.timezone(FIRST_TO_START_A_DAY.utcoffset(None), LeadMark.marked_at), Date),
    ).desc(),
    LeadMark.marked_at.desc(),
    LeadMark.id.desc(),
)
