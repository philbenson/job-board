"""The line that tells one printed report from another."""

from datetime import date

from job_board.evaluation.run_line import run_line


def test_it_names_the_model_the_effort_the_instructions_and_the_day() -> None:
    line = run_line("a-model", "low", "Rate it.", date(2026, 3, 9))
    assert line == "Measured: a-model, effort low, instructions 017cc9e4, on 2026-03-09"


def test_it_changes_with_a_single_letter_of_the_instructions() -> None:
    day = date(2026, 3, 9)
    one, other = (run_line("a-model", "low", text, day) for text in ("Rate it.", "Rate it!"))
    assert one != other
