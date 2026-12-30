"""The day that a person says something happened: an application, a pass, or an update on one.

What may be given is said here once, and so is the order that the day puts marks in.
"""

from datetime import UTC, date, datetime, timedelta, timezone

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError
from sqlalchemy import Date, cast, func

from job_board.models import LeadMark

EARLIEST_DAY = date(2000, 1, 1)  # an earlier one is a year typed short
FURTHEST_AHEAD = timedelta(hours=14)  # no place on Earth is further ahead of UTC

# By the day it happened where they gave one, else by the latest day that the click fell on
# anywhere. In UTC, a click early in a day in Asia could come below a mark of the day before.
LATEST_MARK_FIRST = (
    func.coalesce(
        LeadMark.happened_on, cast(func.timezone(FURTHEST_AHEAD, LeadMark.marked_at), Date)
    ).desc(),
    LeadMark.marked_at.desc(),
    LeadMark.id.desc(),
)


def today_somewhere(now: datetime) -> date:
    """The latest date it is anywhere: the service is not told where a person is."""
    return now.astimezone(timezone(FURTHEST_AHEAD)).date()


def day_gone_by(advice: str) -> AfterValidator:
    """Takes a day that has begun somewhere. The refusal of a later one ends with ``advice``,
    which says what to do instead.
    """

    def checked(day: date) -> date:
        if day < EARLIEST_DAY:
            raise PydanticCustomError(
                "day_too_early", "The day cannot be before January 1, 2000: type the year in full"
            )
        if day > today_somewhere(datetime.now(UTC)):
            raise PydanticCustomError(
                "day_to_come", "The day cannot be after today: {advice}", {"advice": advice}
            )
        return day

    return AfterValidator(checked)
