"""How many marks in a row on one letter each check of a person's text keeps."""

import time
from collections.abc import Callable
from unicodedata import normalize

import pytest

from job_board.interview.answer_text import checked_answer
from job_board.resumes.text_rules import checked_resume_text, cleaned
from job_board.text.short_text import checked_text

type Check = Callable[[str], str]

ABOVE = "\u0301"  # an acute accent
BELOW = "\u0316"  # a grave accent below, which is put before every mark above the letter
TWO_ABOVE = "\u0344"  # one character that is taken apart into two marks

each_check = pytest.mark.parametrize(
    "check",
    [checked_text("a rule", 300), checked_resume_text, cleaned, checked_answer],
    ids=["the profile", "a saved resume", "a resume read from its file", "an answer"],
)


@each_check
def test_a_long_run_of_marks_in_the_wrong_order_is_cut_at_once(check: Check) -> None:
    # A text is checked on the event loop, where nobody else is answered meanwhile. Putting
    # a run in order takes the square of its length, and this one several seconds.
    started = time.monotonic()
    kept = check("x" + TWO_ABOVE * 30_000 + BELOW * 30_000)
    assert time.monotonic() - started < 1
    assert kept == normalize("NFC", "x" + TWO_ABOVE * 15)


@each_check
@pytest.mark.parametrize("run", [31, 60])
def test_the_first_thirty_marks_of_a_run_are_kept_and_kept_again(check: Check, run: int) -> None:
    sent = ("x" + (ABOVE + BELOW) * 30)[: 1 + run]
    kept = check(f"{sent}yz")
    assert kept == f"x{BELOW * 15}{ABOVE * 15}yz"
    assert check(kept) == kept


@each_check
@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("\u00e9" + BELOW * 30, "e" + ABOVE + BELOW * 29),
        ("x" + BELOW * 29 + TWO_ABOVE, "x" + BELOW * 29 + "\u0308"),
        (("x" + BELOW * 30) * 3, ("x" + BELOW * 30) * 3),
    ],
    ids=[
        "the accent of a composed letter is the first",
        "one character of two marks at the bound",
        "each letter has its own thirty",
    ],
)
def test_marks_are_counted_as_they_are_taken_apart(check: Check, sent: str, kept: str) -> None:
    assert check(sent) == normalize("NFC", kept)
