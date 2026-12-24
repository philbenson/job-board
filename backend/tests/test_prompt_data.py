"""Text put between a prompt's tags, where it holds no tag and must go out as it came."""

import json

import pytest

from job_board.prompt_data import tag_breaker

as_data = tag_breaker("job", "found")


@pytest.mark.parametrize(
    "words",
    [
        r"Keep the build in C:\new\found, or in \\share\job",
        r"Match <\d/found> and <\w job>, not <\d+/found>",
        r"a \< b, \n </div>\n<b\found>",
        r"<\u0041/found> and <\\n/job>",
        "Fewer than <5 found.\nNo job\tis <\n5",
    ],
)
def test_ordinary_text_that_holds_a_backslash_is_sent_as_it_was(words: str) -> None:
    assert as_data(words) == words
    written = json.dumps({"title": words}, ensure_ascii=False)
    assert as_data(written) == written
