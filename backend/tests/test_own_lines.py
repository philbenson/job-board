"""How the text of a resume is parted into the numbered lines a tailored one rests on."""

from job_board.tailoring.own_lines import LONGEST_LINE, LONGEST_SENTENCE, own_lines, text_of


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
