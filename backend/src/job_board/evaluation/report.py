"""The marks of several cases as a plain table: a line each, an overall line, then what went wrong.

A measure is anything counted or noted about a case beside its marks. Overall,
a number is added up, and a word is counted: "2 finished, 1 hit the limit".
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from job_board.evaluation.marking import Marks, Outcome

_NOT_RIGHT: tuple[Outcome, ...] = ("guess", "wrong", "missing")  # the worst first
_GAP = "  "


@dataclass(frozen=True)
class Case:
    """One case marked, with the measures taken of it; every case has the same measures."""

    name: str
    marks: Marks
    measures: Mapping[str, int | str]


def _fields_right(right: int, expected: int) -> str:
    # Cut, never rounded up, so only a case with every field right says 100%. In whole
    # numbers: as fractions, 29 of 50 falls just short of the 58 it is.
    percent = right * 100 // expected if expected else 100
    return f"{right} of {expected} ({percent}%)"


def _overall(values: Sequence[int | str]) -> str:
    if all(isinstance(value, int) for value in values):
        return str(sum(value for value in values if isinstance(value, int)))
    return ", ".join(f"{count} {value}" for value, count in Counter(values).items())


def _table(rows: Sequence[Sequence[str]]) -> list[str]:
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return [
        _GAP.join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def report(cases: Sequence[Case], unmarked: Sequence[str] = ()) -> str:
    """The table of ``cases``, at least one, then a line for each thing that went wrong in each.

    ``unmarked`` names the cases that ended with no marks. They have no row, so
    without a line of their own a table of what is left would look complete.
    """
    measures = list(cases[0].measures)
    rows = [["", "fields right", "guesses", "early guesses", *measures]]
    rows += [
        [
            case.name,
            _fields_right(case.marks.count("right"), case.marks.expected),
            str(case.marks.count("guess")),
            str(len(case.marks.early)),
            *(str(case.measures[measure]) for measure in measures),
        ]
        for case in cases
    ]
    rows.append(
        [
            "overall",
            _fields_right(
                sum(case.marks.count("right") for case in cases),
                sum(case.marks.expected for case in cases),
            ),
            str(sum(case.marks.count("guess") for case in cases)),
            str(sum(len(case.marks.early) for case in cases)),
            *(_overall([case.measures[measure] for case in cases]) for measure in measures),
        ]
    )
    lines = _table(rows)
    if unmarked:
        lines.append(f"no marks for {', '.join(unmarked)}: the overall line leaves them out")
    for case in cases:
        problems = [
            f"{outcome}: {', '.join(names)}"
            for outcome in _NOT_RIGHT
            if (names := case.marks.named(outcome))
        ]
        if case.marks.early:
            problems.append(f"guessed early: {', '.join(case.marks.early)}")
        if problems:
            lines += ["", case.name, *(f"{_GAP}{problem}" for problem in problems)]
    return "\n".join(lines)
