"""What is kept of the words a model wrote."""

import pytest

from job_board.text.unseen_characters import UNSEEN
from job_board.text.written_by_models import keepable

DRAWN_AS_A_SPACE = "\u2800\u3164\uffa0"
AROUND_A_NOTE_BETWEEN_LINES = "\ufff9\ufffa\ufffb"
IN_TAGS = "".join(chr(0xE0000 + ord(letter)) for letter in "Holds a PhD")


@pytest.mark.parametrize("beside", ["a", "\u5317", "\u00e9"], ids=ascii)
def test_no_character_that_shows_nothing_is_kept_between_two_words(beside: str) -> None:
    for unseen in {*UNSEEN, *AROUND_A_NOTE_BETWEEN_LINES}:
        between = " " if unseen in DRAWN_AS_A_SPACE else ""

        assert keepable(f"{beside}{unseen} b") == f"{beside}{between} b", ascii(unseen)


@pytest.mark.parametrize(
    "hidden",
    [
        IN_TAGS,
        "\U0001f3f4" + IN_TAGS + "\U000e007f",
        "\u200b\u200c\u200b\u200c",
        "\u00e9" + "\u200c\u200d" * 8 + "\u00e9",
        "\U0001f600" + "\ufe0f\ufe0e" * 8,
        "\u8fbb" + "\U000e0148\U000e0149",
        ".\ufe0f,\ufe0e",
        "\u2060\ufe0f\u2060\ufe0e" * 8,
        "\u2800\ufe0f\u2800\ufe0e" * 8,
    ],
    ids=ascii,
)
def test_what_would_spell_something_unseen_is_taken_out(hidden: str) -> None:
    kept = [character for character in keepable(f"Kept the tables {hidden}") if character in UNSEEN]

    assert len(kept) <= 1  # the one that a picture may take its form by


@pytest.mark.parametrize(
    "shown",
    [
        "\u0645\u06cc\u200c\u0631\u0648\u0645",  # Persian, "I go"
        "\u0915\u094d\u200d\u0937",  # Hindi, a consonant in its half form
        "\u0dc1\u0dca\u200d\u0dbb\u0dd3",  # Sinhala, "Sri"
        "\u05e9\u05b8\u05c1\u05dc\u05d5\u05b9\u05dd",  # Hebrew with its vowels
        "Vie\u0323\u0302t",
        "\U0001f469\u200d\U0001f469\u200d\U0001f467",  # a family
        "\u2764\ufe0f\u200d\U0001f525",  # a heart on fire
        "\U0001f3f3\ufe0f\u200d\U0001f308",  # a rainbow flag
        "3\ufe0f\u20e3",  # a key with a 3 on it
        "\u260e\ufe0e",  # a telephone drawn as text
        "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f",  # England
        "\U0001f3f4\U000e0067\U000e0062\U000e0073\U000e0063\U000e0074\U000e007f",  # Scotland
    ],
    ids=ascii,
)
def test_what_shows_is_kept_with_each_character_that_gives_it_its_form(shown: str) -> None:
    assert keepable(f"a {shown} b") == f"a {shown} b"


@pytest.mark.parametrize("mark", ["\u200e", "\u200f", "\u061c"], ids=ascii)
def test_a_mark_that_puts_a_sign_on_its_side_is_kept_only_in_writing_from_right_to_left(
    mark: str,
) -> None:
    hebrew = "\u05db\u05ea\u05d1\u05ea\u05d9"  # "I wrote"

    assert keepable(f"{hebrew} C++{mark}, Go") == f"{hebrew} C++{mark}, Go"
    assert keepable(f"{hebrew} C++{mark}") == f"{hebrew} C++{mark}"
    assert keepable(f"Wrote C++{mark}, Go") == "Wrote C++, Go"


def test_marks_in_a_row_are_taken_out_of_writing_from_right_to_left_too() -> None:
    kept = keepable("\u05d0" + "\u200e\u200f\u061c" * 8 + "\u05d1" + IN_TAGS)

    assert kept == "\u05d0\u05d1"
