"""How the text of a resume is parted into the numbered lines a tailored one rests on."""

import pytest

from job_board.tailoring.own_lines import (
    LONGEST_LINE,
    LONGEST_SENTENCE,
    MOST_LINES_ADDED,
    own_lines,
    text_of,
    whole_sentences,
)


def test_the_lines_that_say_something_are_numbered_in_order() -> None:
    lines = own_lines("  Mara Quill \n\n\t\nSkills\r\nGo, Python\n")

    assert lines == ["Mara Quill", "Skills", "Go, Python"]


def test_a_paragraph_on_one_line_is_parted_at_the_ends_of_its_sentences() -> None:
    sentence = f"Ran the harbour service, version 1.2, for {'many ' * 20}years."
    paragraph = " ".join([sentence] * 6)

    lines = own_lines(paragraph)

    assert len(lines) == 3
    assert all(len(line) <= LONGEST_LINE and line.endswith("years.") for line in lines)
    assert " ".join(lines) == paragraph


def test_a_sentence_without_an_end_is_parted_between_two_words() -> None:
    words = " ".join(f"word{number}" for number in range(500))

    lines = own_lines(words)

    assert all(len(line) <= LONGEST_SENTENCE for line in lines)
    assert " ".join(lines) == words


def test_a_word_is_joined_only_to_the_line_that_follows_its_own() -> None:
    lines = ["Moved to Post-", "greSQL", "Go"]

    assert text_of(lines, [2, 1, 2]) == "Moved to Post-\ngreSQL"
    assert text_of(lines, [1, 3]) == "Moved to Post-\n\nGo"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("- Helped the platform team, over two years, with the plans to", "design and build it"),
        ("- Not yet used in production: Rust,", "Kubernetes and Terraform"),
        ("Reported to the", "Director of Engineering"),
        ("Led a team on the har-", "Bour scheduling service"),
        ("BSc in Physics, Harbour State College", "expected June 2027"),
        ("\u8d1f\u8d23\u5e73\u53f0\uff0c", "\u534f\u52a9\u56e2\u961f"),
    ],
)
def test_the_two_lines_of_one_sentence_are_taken_together(before: str, after: str) -> None:
    lines = ["Quillfeather", before, after, "Skills"]

    assert whole_sentences(lines, [2]) == [2, 3]
    assert whole_sentences(lines, [3]) == [2, 3]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Kept the tide tables of the harbour, and", "\u2022 designed the timetable"),
        ("Kept the tide tables of the harbour, and", "- designed the timetable"),
        ("Kept the tide tables of the harbour, and", "o designed the timetable"),
        ("Kept the tide tables of the harbour, and", "2. designed the timetable"),
        ("Kept the tide tables of the harbour.", "designed the timetable"),
        ("Tools used to keep the tide tables:", "pandas and Terraform"),
        ("Kept the tide tables of the harbour", "Designed the timetable"),
        ("Skills", "pandas and Terraform"),
        ("12 Example Street, Port Example, Halifax", "mara.quill@example.com"),
    ],
)
def test_a_line_that_begins_a_thing_of_its_own_is_not_taken_with_the_one_before(
    before: str, after: str
) -> None:
    assert whole_sentences([before, after], [1]) == [1]
    assert whole_sentences([before, after], [2]) == [2]


def test_a_sentence_is_followed_to_where_it_begins_and_ends_and_no_further() -> None:
    lines = [
        "Mara Quill keeps the harbour running for all who",
        "sail. She helped the platform team, over two years,",
        "with the plans to design, build and look after",
        "the payments service. She likes the sea and",
        "the tide tables.",
    ]

    assert whole_sentences(lines, [3]) == [2, 3, 4]


def test_no_more_than_a_few_lines_are_taken_with_one() -> None:
    lines = [f"kept the tables of harbour number {number}" for number in range(100)]

    assert whole_sentences(lines, [50]) == list(
        range(50 - MOST_LINES_ADDED, 50 + MOST_LINES_ADDED + 1)
    )
