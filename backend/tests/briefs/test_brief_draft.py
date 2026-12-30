"""What is read of a model's reply as a brief, and which replies are none."""

import json
from typing import Any

import pytest
from langchain_core.exceptions import ModelRefusalError
from langchain_core.messages import AIMessage

from job_board.briefs.draft import (
    MAX_FITS,
    MAX_GAPS,
    MAX_LINE_LENGTH,
    MAX_NOT_SAID,
    MAX_QUESTIONS,
    MAX_SENTENCES,
    Draft,
    draft_in,
)
from job_board.model_runs.run_errors import EmptyReply, ModelDeclined, ReplyCutOff
from job_board.providers.anthropic import ANTHROPIC

FIT = {"asked": "Go", "have": "Six years of it.", "words": "Go, 6 years"}
GAP = {"asked": "Kubernetes", "say": "Say it is new to you."}
WHOLE: dict[str, Any] = {
    "job": ["They build harbour software."],
    "fits": [FIT],
    "gaps": [GAP],
    "questions": ["Who runs the harbour?"],
    "not_said": ["The pay."],
}


def reply(text: str, *, stop_reason: str = "end_turn") -> dict[str, Any]:
    raw = AIMessage(text, response_metadata={"stop_reason": stop_reason})
    return {"raw": raw, "parsed": None, "parsing_error": None}


def read(**fields: Any) -> dict[str, Any]:
    return draft_in(ANTHROPIC, reply(json.dumps({**WHOLE, **fields}))).draft.model_dump()


def broken(whole: dict[str, str]) -> list[dict[str, Any]]:
    """The line of several parts `whole`, broken in each way it can be."""
    return [
        line
        for part in whole
        for line in (
            {**whole, part: ""},
            {**whole, part: 3},
            {**whole, part: "x" * (MAX_LINE_LENGTH + 1)},
            {key: value for key, value in whole.items() if key != part},
        )
    ]


def test_a_reply_that_keeps_the_rules_is_read_whole() -> None:
    assert read() == WHOLE


@pytest.mark.parametrize("name", ["job", "questions", "not_said"])
def test_a_line_that_breaks_a_rule_leaves_its_list(name: str) -> None:
    lines = [None, 7, "", " \n ", "x" * (MAX_LINE_LENGTH + 1), ["a"], "Kept. ", "Kept."]

    assert read(**{name: lines})[name] == ["Kept."]


def test_a_line_is_one_line_with_nothing_in_it_that_cannot_be_kept_or_shown() -> None:
    shown = read(job=["They\nbuild\u2028harbour \x00software\u202e.\ud800"])

    assert shown["job"] == ["They build harbour software."]


@pytest.mark.parametrize(("name", "whole"), [("fits", FIT), ("gaps", GAP)])
def test_a_line_of_several_parts_is_read_only_with_them_all(
    name: str, whole: dict[str, str]
) -> None:
    sent = [*broken(whole), "a line", whole, whole, {**whole, "more": "x"}]

    assert read(**{name: sent})[name] == [whole]


def test_the_fits_that_could_not_be_used_are_counted_and_no_others_that_were_left_out() -> None:
    unusable = [*broken(FIT), "a line", None]
    more_than_the_most = [{**FIT, "asked": f"Number {number}"} for number in range(MAX_FITS + 3)]
    sent = [*unusable, *more_than_the_most, more_than_the_most[0]]

    answer = draft_in(ANTHROPIC, reply(json.dumps({**WHOLE, "fits": sent, "gaps": broken(GAP)})))

    assert len(answer.draft.fits) == MAX_FITS
    assert answer.unusable_fits == len(unusable)


@pytest.mark.parametrize("fits", [[FIT], [], None, "a line"])
def test_no_fit_is_counted_where_each_could_be_used_or_none_was_given(fits: object) -> None:
    assert draft_in(ANTHROPIC, reply(json.dumps({**WHOLE, "fits": fits}))).unusable_fits == 0


@pytest.mark.parametrize(
    ("name", "most"),
    [
        ("job", MAX_SENTENCES),
        ("fits", MAX_FITS),
        ("gaps", MAX_GAPS),
        ("questions", MAX_QUESTIONS),
        ("not_said", MAX_NOT_SAID),
    ],
)
def test_a_list_is_cut_at_its_most(name: str, most: int) -> None:
    def line(number: int) -> object:
        if name == "fits":
            return {**FIT, "asked": f"Number {number}"}
        return {**GAP, "asked": f"Number {number}"} if name == "gaps" else f"Number {number}"

    lines = [line(number) for number in range(most + 3)]

    assert read(**{name: lines})[name] == lines[:most]


@pytest.mark.parametrize("missing", [name for name in WHOLE if name != "job"])
def test_a_list_that_is_missing_or_is_no_list_reads_as_empty(missing: str) -> None:
    without = {name: value for name, value in WHOLE.items() if name != missing}

    for text in (json.dumps(without), json.dumps({**without, missing: "a line"})):
        assert draft_in(ANTHROPIC, reply(text)).draft.model_dump() == {**WHOLE, missing: []}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "I would rather talk.",
        '{"job": ["They build',
        "[]",
        json.dumps({**WHOLE, "job": []}),
        json.dumps({**WHOLE, "job": [" "]}),
        json.dumps({name: value for name, value in WHOLE.items() if name != "job"}),
    ],
)
def test_a_reply_that_says_nothing_of_the_job_is_an_empty_one_and_is_never_quoted(
    text: str,
) -> None:
    with pytest.raises(EmptyReply) as raised:
        draft_in(ANTHROPIC, reply(text))

    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__


def test_a_reply_cut_off_or_declined_says_which() -> None:
    with pytest.raises(ReplyCutOff):
        draft_in(ANTHROPIC, reply('{"job": ["They', stop_reason="max_tokens"))
    with pytest.raises(ModelDeclined):
        draft_in(ANTHROPIC, reply("", stop_reason="refusal"))
    with pytest.raises(ModelDeclined):
        draft_in(ANTHROPIC, {**reply(""), "parsing_error": ModelRefusalError("no")})


def test_the_form_asked_for_is_flat_with_every_field_required_and_no_bounds() -> None:
    schema = Draft.model_json_schema()

    for form in (schema, *schema["$defs"].values()):
        assert form["required"] == list(form["properties"])
    kinds = {"$ref", "additionalProperties", "description", "items", "properties", "required"}
    kinds |= {"title", "type", "$defs"}
    for form in (schema, *schema["$defs"].values()):
        assert set(form) <= kinds
        for field in form["properties"].values():
            assert set(field) <= kinds
