"""How a person is told how long until they may ask again."""

from datetime import timedelta
from math import ceil


def in_words(wait: timedelta) -> str:
    """How long from now, in hours and minutes, as no time zone of theirs is known."""
    hours, minutes = divmod(max(1, ceil(wait / timedelta(minutes=1))), 60)
    return " and ".join(
        f"{count} {unit}" if count == 1 else f"{count} {unit}s"
        for count, unit in ((hours, "hour"), (minutes, "minute"))
        if count
    )
