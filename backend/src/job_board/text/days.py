"""The days that a person may say something happened on."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone

from pydantic_core import PydanticCustomError

EARLIEST_DAY = date(2000, 1, 1)  # an earlier one is a year typed short
FIRST_TO_START_A_DAY = timezone(timedelta(hours=14))  # no place on Earth is further ahead


def today_somewhere(now: datetime) -> date:
    """The latest date it is anywhere: the service is not told where a person is."""
    return now.astimezone(FIRST_TO_START_A_DAY).date()


def day_up_to_today(advice: str = "") -> Callable[[date], date]:
    """``advice`` ends what is said of a day that has not come yet."""

    def check(day: date) -> date:
        if day < EARLIEST_DAY:
            raise PydanticCustomError(
                "day_too_early", "The day cannot be before January 1, 2000: type the year in full"
            )
        if day > today_somewhere(datetime.now(UTC)):
            raise PydanticCustomError("day_to_come", f"The day cannot be after today{advice}")
        return day

    return check
