"""The sentences that count the profile's sections, and the page's table of them, leave none out."""

from pathlib import Path

import pytest

from job_board.interview.prompt import INSTRUCTIONS
from job_board.profiles.profile import Profile

SECTIONS = list(Profile.model_fields)
# With one more section than the last here, add the next word.
NUMBER = {8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}[len(SECTIONS)]
PAGE = (Path(__file__).parents[2] / "docs" / "what-it-does.md").read_text()


@pytest.mark.parametrize(
    ("place", "words"),
    [
        ("INSTRUCTIONS in interview/prompt.py", INSTRUCTIONS),
        ("*The profile* in docs/what-it-does.md", PAGE),
    ],
    ids=["instructions", "page"],
)
def test_the_sections_are_counted_right(place: str, words: str) -> None:
    count = f"The profile has {NUMBER} sections"
    assert count in words, f'{place} should say "{count}", and then what each of them holds'


def test_the_page_has_a_row_for_each_section() -> None:
    part = PAGE.split("\n## The profile\n")[1].split("\n## ")[0]
    rows = sum(line.startswith("|") for line in part.splitlines()) - 2  # its titles and the dashes
    assert rows == len(SECTIONS), (
        f"the table of *The profile* in docs/what-it-does.md has {rows} rows. It should have one "
        f"for each of these, with what it holds: {', '.join(SECTIONS)}"
    )
