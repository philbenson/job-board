import time

import pytest

from job_board.job_notes.note import MAX_NOTE_LENGTH
from job_board.text.addresses_left_out import given_words


@pytest.mark.parametrize(
    ("before", "repeated", "after"), [("", "a", ""), ("https:", ".", ""), ("https:", ".", "a")]
)
def test_a_long_run_that_is_almost_an_address_is_read_in_no_time(
    before: str, repeated: str, after: str
) -> None:
    started = time.monotonic()
    given_words(before + repeated * 5 * MAX_NOTE_LENGTH + after)
    assert time.monotonic() - started < 1  # far less, or else many seconds
