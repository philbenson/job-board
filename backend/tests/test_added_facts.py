"""What a line of a tailored resume may say, held to a table of invented ones."""

import re
from pathlib import Path
from typing import NamedTuple, get_args

import pytest

from job_board.tailoring.added_facts import Added, added_fact
from job_board.tailoring.own_lines import own_lines, text_of

TABLE = Path(__file__).with_name("invented_rewordings.txt")
STANDS = {"stands", "limit"}  # a limit adds something the check cannot tell, so it stands too


class Row(NamedTuple):
    rests_on: list[int]
    becomes: str
    line: str


def read_table() -> tuple[list[str], list[Row]]:
    """The invented resume, and the rows that follow it."""
    resume: list[str] = []
    rows: list[Row] = []
    in_resume = False
    for written in TABLE.read_text(encoding="utf-8").splitlines():
        entry = re.sub(r"\\u([0-9a-f]{4})", lambda code: chr(int(code[1], 16)), written)
        if entry.startswith("=="):
            in_resume = entry == "== The resume"
        elif in_resume and entry:
            number, line = entry.split(" ", 1)
            assert int(number) == len(resume) + 1
            resume.append(line)
        elif entry and not entry.startswith("#"):
            numbers, becomes, line = (part.strip() for part in entry.split("|", 2))
            rows.append(Row([int(number) for number in numbers.split()], becomes, line))
    return resume, rows


RESUME, ROWS = read_table()


@pytest.mark.parametrize("row", ROWS, ids=lambda row: f"{row.rests_on} {row.becomes}: {row.line!a}")
def test_a_line_is_refused_for_what_it_adds_and_stands_otherwise(row: Row) -> None:
    added = added_fact(row.line, text_of(RESUME, row.rests_on))

    assert added == (None if row.becomes in STANDS else row.becomes)


def test_the_table_has_a_line_for_each_kind_of_addition() -> None:
    becomes = [row.becomes for row in ROWS]

    assert {*STANDS, *get_args(Added.__value__)} == set(becomes)


def test_each_line_of_the_resume_stands_as_a_copy_of_itself() -> None:
    lines = own_lines("\n".join(RESUME))

    assert lines == RESUME
    assert [added_fact(line, line) for line in lines] == [None] * len(lines)
