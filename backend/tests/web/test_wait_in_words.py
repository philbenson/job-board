from datetime import timedelta

import pytest

from job_board.web.wait_in_words import in_words


@pytest.mark.parametrize(
    ("wait", "said"),
    [
        (timedelta(seconds=-5), "1 minute"),  # the two clocks differ, or it has just come
        (timedelta(seconds=61), "2 minutes"),
        (timedelta(hours=1), "1 hour"),
        (timedelta(hours=23, minutes=1), "23 hours and 1 minute"),
    ],
)
def test_the_wait_is_said_in_hours_and_minutes_and_never_too_short(
    wait: timedelta, said: str
) -> None:
    assert in_words(wait) == said
