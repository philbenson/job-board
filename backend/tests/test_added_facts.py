"""What a line of a tailored resume may say, held to a table of invented ones."""

import re
import time
from pathlib import Path
from typing import NamedTuple, get_args

import pytest

from job_board.tailoring.added_facts import Added, Source, added_fact
from job_board.tailoring.languages import is_in_english
from job_board.tailoring.own_lines import own_lines, text_of
from job_board.tailoring.ranks import lowered_titles
from job_board.tailoring.said_of import says_a_no_otherwise

TABLE = Path(__file__).with_name("invented_rewordings.txt")
STANDS = {"stands", "limit"}  # a limit adds something the check cannot tell, so it stands too


class Row(NamedTuple):
    resume: list[str]
    rests_on: list[int]
    becomes: str
    line: str


def read_table() -> tuple[list[list[str]], list[Row]]:
    """The invented resumes, and the rows that follow each."""
    resumes: list[list[str]] = []
    rows: list[Row] = []
    in_resume = False
    for written in TABLE.read_text(encoding="utf-8").splitlines():
        entry = re.sub(r"\\u([0-9a-f]{4})", lambda code: chr(int(code[1], 16)), written)
        if entry.startswith("=="):
            in_resume = entry.startswith(("== The resume", "== A resume"))
            if in_resume:
                resumes.append([])
        elif in_resume and entry:
            number, line = entry.split(" ", 1)
            assert int(number) == len(resumes[-1]) + 1
            resumes[-1].append(line)
        elif entry and not entry.startswith("#"):
            numbers, becomes, line = (part.strip() for part in entry.split("|", 2))
            rests_on = [int(number) for number in numbers.split()]
            rows.append(Row(resumes[-1], rests_on, becomes, line))
    return resumes, rows


RESUMES, ROWS = read_table()


@pytest.mark.parametrize("row", ROWS, ids=lambda row: f"{row.rests_on} {row.becomes}: {row.line!a}")
def test_a_line_is_refused_for_what_it_adds_and_stands_otherwise(row: Row) -> None:
    in_english = is_in_english(row.resume)

    source = Source(text_of(row.resume, row.rests_on))
    added = added_fact(row.line, source, in_english=in_english)

    assert added == (None if row.becomes in STANDS else row.becomes)


def test_the_table_has_a_line_for_each_kind_of_addition() -> None:
    becomes = [row.becomes for row in ROWS]

    assert {*STANDS, *get_args(Added.__value__)} == set(becomes)


@pytest.mark.parametrize("resume", RESUMES, ids=lambda resume: ascii(resume[0]))
def test_each_line_of_a_resume_stands_as_a_copy_of_itself(resume: list[str]) -> None:
    lines = own_lines("\n".join(resume))

    assert lines == resume
    assert {added_fact(line, Source(line), in_english=False) for line in lines} == {None}


def test_a_line_of_many_titles_and_no_mark_is_not_read_again_from_each_of_them() -> None:
    of_titles = "ba md " * 2_500

    began = time.perf_counter()
    lowered = lowered_titles(of_titles)
    denied = says_a_no_otherwise("Took a course", of_titles)
    took = time.perf_counter() - began

    assert (lowered, denied) == ({"ba": {frozenset()}, "md": {frozenset()}}, False)
    assert took < 1  # it takes a hundredth, and a reading from each title takes seconds
