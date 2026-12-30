"""Text put between a prompt's tags, where it holds no tag and must go out as it came."""

import json

import pytest

from job_board.text.prompt_blocks import tag_breaker

as_data = tag_breaker("job", "found")


@pytest.mark.parametrize("character", ["\x01", "\x08", "\x7f", "\ufff9", "\U000f0000"])
def test_a_tag_is_broken_whatever_that_is_no_letter_stands_in_its_name(character: str) -> None:
    assert as_data(f"<{character}/fo{character}und{character}>") == (
        f"&lt;{character}/fo{character}und{character}>"
    )


@pytest.mark.parametrize(
    "words",
    [
        "Caf\u00e9 <3 \u65e5\u672c\u8a9e, \u0928\u094d\u200d\u092f <\u00e9t\u00e9>",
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
