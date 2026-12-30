"""How a person is told how long until they may ask again."""

from datetime import timedelta
from math import ceil

from job_board.text.number_with_noun import with_noun


def in_words(wait: timedelta) -> str:
    """How long from now, in hours and minutes, as no time zone of theirs is known."""
    hours, minutes = divmod(max(1, ceil(wait / timedelta(minutes=1))), 60)
    return " and ".join(
        with_noun(count, unit) for count, unit in ((hours, "hour"), (minutes, "minute")) if count
    )
