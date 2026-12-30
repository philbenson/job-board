"""The table of marks, on cases that have nothing to do with interviews."""

from job_board.evaluation.marking import Marks, Outcome
from job_board.evaluation.report import Case, report

ALL_RIGHT = Case("first", Marks({"a": "right", "b": "right"}, 2), {"tries": 3, "ended": "done"})
MIXED = Case(
    "second",
    Marks({"a": "missing", "b": "wrong", "c": "guess", "d": "guess"}, 3, early=("b",)),
    {"tries": 4, "ended": "gave up"},
)


def test_a_line_per_case_and_one_overall_then_what_went_wrong_the_worst_first() -> None:
    assert report([ALL_RIGHT, MIXED]) == "\n".join(
        [
            "         fields right   guesses  early guesses  tries  ended",
            "first    2 of 2 (100%)  0        0              3      done",
            "second   0 of 3 (0%)    2        1              4      gave up",
            "overall  2 of 5 (40%)   2        1              7      1 done, 1 gave up",
            "",
            "second",
            "  guess: c, d",
            "  wrong: b",
            "  missing: a",
            "  guessed early: b",
        ]
    )


def test_nothing_follows_the_table_when_every_field_is_right() -> None:
    assert report([ALL_RIGHT]).splitlines()[-1].startswith("overall  2 of 2 (100%)")


def test_the_cases_with_no_marks_are_named_right_under_the_overall_line() -> None:
    lines = report([ALL_RIGHT, MIXED], unmarked=["third", "fourth"]).splitlines()
    assert lines[4:6] == ["no marks for third, fourth: the overall line leaves them out", ""]


def test_a_share_is_cut_so_only_every_field_right_says_100_percent() -> None:
    outcomes: dict[str, Outcome] = {str(number): "right" for number in range(299)}
    outcomes["last"] = "missing"
    nearly = Case("nearly", Marks(outcomes, 300), {})
    assert "299 of 300 (99%)" in report([nearly])


def test_a_share_is_worked_out_in_whole_numbers_so_it_is_never_one_short() -> None:
    outcomes: dict[str, Outcome] = {
        str(number): "right" if number < 29 else "missing" for number in range(50)
    }
    assert "29 of 50 (58%)" in report([Case("half", Marks(outcomes, 50), {})])
