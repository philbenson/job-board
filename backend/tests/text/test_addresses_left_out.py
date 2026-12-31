import time

import pytest

from job_board.job_notes.note import MAX_NOTE_LENGTH
from job_board.text.addresses_left_out import given_words
from job_board.text.unseen_characters import UNSEEN


@pytest.mark.parametrize(
    ("words", "given"),
    [
        ("w\u200dww.a.example.com/x", "(web address left out)"),
        ("https://a.exam\u200cple.com/x?token=1", "(web address left out)"),
        ("https://a.example.com/\u200cx?token=1", "(web address left out)"),
        ("Read ht\ufe0etps://a.example.com/x first.", "Read (web address left out) first."),
        ("Read www.a.example\u200d\ufe0f\u200c.com/x\u200d.", "Read (web address left out)."),
    ],
)
def test_a_character_that_nobody_sees_hides_no_part_of_an_address(words: str, given: str) -> None:
    assert given_words(words) == given


def test_no_character_that_unicode_draws_as_nothing_hides_the_end_of_an_address() -> None:
    drawn_as_a_space = set("\u2800\u3164\uffa0")  # an address ends there on the page too
    for character in UNSEEN - drawn_as_a_space:
        words = f"https://a.exam{character}ple.com/x?token=1"
        assert given_words(words) == "(web address left out)", hex(ord(character))


@pytest.mark.parametrize(
    ("words", "given"),
    [
        ("Plan\u200dwww.a.example.com", "Plan\u200d(web address left out)"),
        ("Plan\u200dHTTPS://a.example.com", "Plan\u200d(web address left out)"),
        ("Plan\u200dhttp://a.example.com", "Plan\u200d(web address left out)"),
        ("https://a.example.com\u200d then", "(web address left out)\u200d then"),
        # The first letter that is not a plain English one still ends the address.
        ("https://a.example.com\u200cدر", "(web address left out)\u200cدر"),
    ],
)
def test_one_at_the_edge_of_an_address_joins_nothing_to_it(words: str, given: str) -> None:
    assert given_words(words) == given


@pytest.mark.parametrize(
    "words",
    [
        "Call 1\ufe0f\u20e3 then #\ufe0f\u20e3 \u2764\ufe0f",
        "The team \U0001f468\u200d\U0001f469\u200d\U0001f467 and \U0001f3f3\ufe0f\u200d\U0001f308",
        "CV\u200cی من، می\u200cکنم",
        "Go क\u200dष Go",
    ],
)
def test_a_letter_or_an_emoji_that_needs_one_keeps_it(words: str) -> None:
    assert given_words(words) == words


@pytest.mark.parametrize(
    ("before", "repeated", "after"),
    [("", "a", ""), ("https:", ".", ""), ("https:", ".", "a"), ("a", "\u200d", "")],
)
def test_a_long_run_that_is_almost_an_address_is_read_in_no_time(
    before: str, repeated: str, after: str
) -> None:
    started = time.monotonic()
    given_words(before + repeated * 5 * MAX_NOTE_LENGTH + after)
    assert time.monotonic() - started < 1  # far less, or else many seconds
