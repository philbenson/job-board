"""The limits the API's description gives of a text or a list are the ones it is held to."""

from typing import Annotated, Any

import pytest
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from job_board.model_runs.tool_calls import input_schema
from job_board.text.length_limits import LONGEST_TAKEN, MOST_TAKEN, list_up_to, text_up_to
from job_board.text.short_text import fold

Word = Annotated[str, text_up_to("a word", 5)]


class Words(BaseModel):
    words: Annotated[list[Word], Field(max_length=30), list_up_to("words", 3, fold)]


def test_the_description_gives_the_limit_beside_the_most_that_may_be_sent() -> None:
    words = Words.model_json_schema()["properties"]["words"]

    assert words[MOST_TAKEN] == 3
    assert words["maxItems"] == 30
    # No maxLength, which would refuse the longer texts that the next test sends.
    assert words["items"] == {"type": "string", LONGEST_TAKEN: 5}


@pytest.mark.parametrize("sent", ["abcde", "  abcde\n", "abcde\u0301"])
def test_a_text_is_counted_trimmed_and_composed(sent: str) -> None:
    assert len(TypeAdapter(Word).validate_python(sent)) == 5


def test_a_text_or_a_list_past_its_limit_is_refused() -> None:
    with pytest.raises(ValidationError, match="A word can be at most 5 characters"):
        TypeAdapter(Word).validate_python("abcdef")
    with pytest.raises(ValidationError, match="You can list at most 3 words"):
        Words(words=["a", "b", "c", "d"])


def test_a_list_is_counted_without_its_repeats() -> None:
    assert Words(words=["a", "b", "A", "c", "B"]).words == ["a", "b", "c"]


def test_a_model_is_sent_neither_name() -> None:
    def names(node: Any) -> set[str]:
        if isinstance(node, dict):
            return set(node).union(*map(names, node.values()))
        return set().union(*map(names, node)) if isinstance(node, list) else set()

    assert names(Words.model_json_schema()) & {LONGEST_TAKEN, MOST_TAKEN}
    assert not names(input_schema(Words)) & {LONGEST_TAKEN, MOST_TAKEN}
