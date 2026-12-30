"""How a tailored resume's numbers are read, where no line of the table of rewordings says it."""

import re
import time

import pytest

from job_board.tailoring import quantities as reads
from job_board.tailoring.quantities import changes_by_or_to, quantities

WORDS = sorted(
    {
        *reads._ONES,  # noqa: SLF001 (a copy would miss a new word)
        *reads._TENS,  # noqa: SLF001 (a copy would miss a new word)
        *reads._ORDINALS,  # noqa: SLF001 (a copy would miss a new word)
        *reads._TIMES,  # noqa: SLF001 (a copy would miss a new word)
        *reads._MAGNITUDES,  # noqa: SLF001 (a copy would miss a new word)
        *reads._MONTHS,  # noqa: SLF001 (a copy would miss a new word)
        *reads._UNITS,  # noqa: SLF001 (a copy would miss a new word)
        *reads._SAID_WITHOUT_A_NUMBER,  # noqa: SLF001 (a copy would miss a new word)
        *(
            word
            for words in reads._BOUNDS.values()  # noqa: SLF001 (a copy would miss a new word)
            for word in re.findall("[a-z]+", words)
        ),
        "hundred",
        "half",
        "fold",
    }
)


@pytest.mark.parametrize("around", ["{}", "2 {}", "2 {} 2019", "{} 2019", "a {} teams", "{} of 3"])
def test_a_word_of_a_number_is_read_the_same_with_the_i_of_turkish(around: str) -> None:
    """A page may be written in either, and a pattern matches both where a table has only one."""
    for word in WORDS:
        text = around.format(word)

        assert quantities(text.replace("i", "\u0131"))[0] == quantities(text)[0]
        assert quantities(text.upper().replace("I", "\u0130")) == quantities(text.upper())


def test_reads_a_long_run_of_numbers_in_no_time() -> None:
    started = time.monotonic()
    assert changes_by_or_to("cut by 5% " + "5% " * 10_000 + "to 5%") == {("5", "%"): {"by", "to"}}
    assert time.monotonic() - started < 5  # it takes far less than a second, or many
