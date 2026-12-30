"""The rating's rules, and the real model factory against a canned local server."""

import secrets
from dataclasses import replace
from typing import Any

import pytest
from canned_anthropic import canned_anthropic, message, rating
from langchain_anthropic import ChatAnthropic
from langchain_core.exceptions import ModelRefusalError, OutputParserException
from langchain_core.language_models import BaseChatModel
from langchain_core.load import dumpd
from langchain_core.runnables import RunnableBinding, RunnableParallel, RunnableSequence
from pydantic import ValidationError
from with_anthropic import anthropic_model

from job_board.profiles.sections import MAX_PAY_USD, Pay
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.anthropic import MODEL as CHECK_MODEL
from job_board.scoring.model import (
    MAX_LINE_LENGTH,
    MAX_LINES,
    MAX_REASON_LENGTH,
    Rating,
    RatingCutOff,
    rating_model,
    reply_seconds,
)


def fake_key() -> str:
    return f"sk-ant-api03-{secrets.token_urlsafe(48)}"


@pytest.mark.parametrize("score", [1, 3, 5])
def test_a_rating_takes_a_score_from_one_to_five(score: int) -> None:
    assert Rating.model_validate({"score": score, "reason": "Fits."}).score == score


@pytest.mark.parametrize("score", [0, 6, -1, 4.0, "4", True])
def test_a_rating_refuses_a_score_that_is_not_a_whole_number_from_one_to_five(
    score: object,
) -> None:
    with pytest.raises(ValidationError):
        Rating.model_validate({"score": score, "reason": "Fits."})


@pytest.mark.parametrize(
    "reason",
    ["", "   ", "x" * (MAX_REASON_LENGTH + 1), "Fits.\nAnd more.", "Fits.\rMore", "A\u2028B"],
)
def test_a_rating_refuses_a_reason_that_is_empty_too_long_or_on_more_than_one_line(
    reason: str,
) -> None:
    with pytest.raises(ValidationError):
        Rating.model_validate({"score": 3, "reason": reason})


@pytest.mark.parametrize(
    "reason",
    [
        "Fine\x00",
        "Fi\x00ne",
        "Fine\x07",
        "Fine\x7f",
        "Fine\x9b",
        "Fine\ud800",
        "Fine\u202e",
        "\u2066Fine",
    ],
    ids=["nul", "inner-nul", "bell", "delete", "c1", "surrogate", "right-to-left", "isolate"],
)
def test_a_rating_refuses_a_reason_holding_a_control_a_surrogate_or_a_direction_control(
    reason: str,
) -> None:
    with pytest.raises(ValidationError):
        Rating.model_validate({"score": 3, "reason": reason})


def test_a_rating_keeps_a_reason_of_the_longest_length_trimmed() -> None:
    reason = "x" * MAX_REASON_LENGTH
    assert Rating.model_validate({"score": 3, "reason": f" {reason}\n"}).reason == reason


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("A clo\u200bse match.", "A close match."),
        ("A close\ufe0f match.", "A close match."),
        ("\u2800A close match.\u200b ", "A close match."),
        ("A close match \u2764\ufe0f", "A close match \u2764\ufe0f"),  # it makes the heart red
        ("x" * MAX_LINE_LENGTH + "\u200b", "x" * MAX_LINE_LENGTH),  # too long only unseen
    ],
    ids=["a space of no width", "a variation selector", "at the ends", "an emoji", "the longest"],
)
def test_a_rating_keeps_no_character_of_a_reason_or_a_line_that_shows_nothing(
    written: str, kept: str
) -> None:
    rating = Rating.model_validate(
        {"score": 3, "reason": written, "matches": [written], "gaps": [written, "\u200b\ufe0f"]}
    )
    assert (rating.reason, rating.matches, rating.gaps) == (kept, [kept], [kept])


def test_a_rating_refuses_a_reason_that_shows_nothing() -> None:
    with pytest.raises(ValidationError, match="is empty"):
        Rating.model_validate({"score": 3, "reason": "\u200b\u2060"})


BARE = {"score": 4, "reason": "A close match."}
DETAILS: dict[str, Any] = {
    "fit": 82,
    "matches": ["Five years of Go", "Has led a platform team"],
    "gaps": ["No Kubernetes"],
    "pay_ask": 190_000,
    "posted_pay_low": 160_000,
    "posted_pay_high": 200_000,
    "workplace": "hybrid",
    "office_days": 2,
}


def details_of(rating: Rating) -> dict[str, Any]:
    return rating.model_dump(exclude={"score", "reason"})


def test_a_rating_takes_every_detail() -> None:
    assert details_of(Rating.model_validate({**BARE, **DETAILS})) == DETAILS


def test_a_rating_with_no_details_is_still_a_rating() -> None:
    assert details_of(Rating.model_validate(BARE)) == {
        **dict.fromkeys(DETAILS),
        "matches": [],
        "gaps": [],
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("fit", 0),
        ("fit", 100),
        ("pay_ask", 1),
        ("pay_ask", MAX_PAY_USD),
        ("posted_pay_low", 1),
        ("posted_pay_high", MAX_PAY_USD),
        ("workplace", "remote"),
        ("workplace", "hybrid"),
        ("workplace", "on-site"),
        ("office_days", 1),
        ("office_days", 5),
    ],
)
def test_a_rating_takes_a_detail_at_each_end_of_its_bounds(field: str, value: object) -> None:
    # A score of 3, the only one that a fit at either end is near enough to.
    assert details_of(Rating.model_validate({**BARE, "score": 3, field: value}))[field] == value


@pytest.mark.parametrize(
    ("score", "fit", "kept"),
    [
        (1, 0, True),
        (1, 50, True),
        (1, 51, False),
        (2, 75, True),
        (2, 76, False),
        (3, 0, True),
        (3, 100, True),
        (4, 25, True),
        (4, 24, False),
        (5, 50, True),
        (5, 49, False),
    ],
)
def test_a_fit_more_than_half_the_scale_from_the_score_is_left_out_alone(
    score: int, fit: int, kept: bool
) -> None:
    rating = Rating.model_validate({**BARE, **DETAILS, "score": score, "fit": fit})

    assert rating.score == score
    assert details_of(rating) == {**DETAILS, "fit": fit if kept else None}


@pytest.mark.parametrize("word", ["Remote", "REMOTE", "Hybrid", "On-Site"])
def test_a_workplace_is_taken_in_any_capitals(word: str) -> None:
    assert Rating.model_validate({**BARE, "workplace": word}).workplace == word.lower()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        *(("fit", value) for value in (-1, 101, 82.0, "82", True, [82])),
        *(("pay_ask", value) for value in (0, -1, MAX_PAY_USD + 1, 190_000.0, "190000", True)),
        *(("posted_pay_low", value) for value in (0, MAX_PAY_USD + 1, 160_000.5, "160k")),
        *(("posted_pay_high", value) for value in (0, MAX_PAY_USD + 1, 200_000.5, "200k")),
        *(("workplace", value) for value in ("onsite", "Remote work", "", 1)),
        *(("office_days", value) for value in (0, 6, 2.5, "2", True)),
    ],
)
def test_a_detail_that_breaks_its_rule_is_left_out_and_the_rest_of_the_rating_kept(
    field: str, value: object
) -> None:
    rating = Rating.model_validate({**BARE, **DETAILS, field: value})
    assert (rating.score, rating.reason) == (4, "A close match.")
    assert details_of(rating) == {**DETAILS, field: None}


def test_posted_pay_with_its_low_above_its_high_is_left_out_whole() -> None:
    backwards = {"posted_pay_low": 200_000, "posted_pay_high": 160_000}
    rating = Rating.model_validate({**BARE, **DETAILS, **backwards})
    assert details_of(rating) == {**DETAILS, "posted_pay_low": None, "posted_pay_high": None}


@pytest.mark.parametrize("field", ["matches", "gaps"])
def test_a_sixth_line_is_left_out_and_the_first_five_kept(field: str) -> None:
    lines = [f"Fact {number}" for number in range(MAX_LINES + 1)]
    rating = Rating.model_validate({**BARE, field: lines})
    assert MAX_LINES == 5
    assert details_of(rating)[field] == lines[:5]


@pytest.mark.parametrize("field", ["matches", "gaps"])
@pytest.mark.parametrize(
    "line",
    [
        "",
        "  ",
        "x" * (MAX_LINE_LENGTH + 1),
        "One\nand two",
        "Nul\x00",
        "Lone\ud800",
        "Turned\u202e",
        "Kept",  # a repeat
        7,
        None,
    ],
    ids=[
        "empty",
        "blank",
        "too-long",
        "two-lines",
        "nul",
        "surrogate",
        "direction",
        "repeat",
        "number",
        "null",
    ],
)
def test_a_line_that_breaks_a_rule_is_left_out_and_the_others_kept(
    field: str, line: object
) -> None:
    longest = "x" * MAX_LINE_LENGTH
    rating = Rating.model_validate({**BARE, field: ["Kept", line, f" {longest} "]})
    assert details_of(rating)[field] == ["Kept", longest]


def test_lines_that_are_not_a_list_are_left_out() -> None:
    rating = Rating.model_validate({**BARE, "matches": "Five years of Go", "gaps": None})
    assert (rating.matches, rating.gaps) == ([], [])


@pytest.mark.parametrize(
    ("ask", "pay", "kept"),
    [
        (190_000, Pay(floor_usd=150_000, ask_usd=180_000), 190_000),
        (150_000, Pay(floor_usd=150_000, ask_usd=180_000), 150_000),
        (149_999, Pay(floor_usd=150_000, ask_usd=180_000), None),
        (190_000, None, None),
        (None, Pay(floor_usd=150_000, ask_usd=180_000), None),
    ],
    ids=["above", "at-the-floor", "below-the-floor", "no-pay-given", "no-ask"],
)
def test_a_pay_ask_is_kept_only_at_or_above_the_floor_the_person_gave(
    ask: int | None, pay: Pay | None, kept: int | None
) -> None:
    assert Rating(score=4, reason="A close match.", pay_ask=ask).ask_within(pay) == kept


@pytest.mark.parametrize(
    ("ask", "low", "high", "kept"),
    [
        (110_000, 100_000, 110_000, True),
        (110_001, 100_000, 110_000, False),
        # A range that ends below the floor: the floor may be asked for, and no more.
        (90_000, 70_000, 80_000, True),
        (90_001, 70_000, 80_000, False),
        (300_000, None, None, True),
        (300_000, 100_000, None, True),  # it states where the pay starts and no top
    ],
)
def test_a_pay_ask_above_both_the_posted_top_and_the_floor_is_left_out(
    ask: int, low: int | None, high: int | None, kept: bool
) -> None:
    rating = Rating(
        score=4, reason="A close match.", pay_ask=ask, posted_pay_low=low, posted_pay_high=high
    )

    asked = rating.ask_within(Pay(floor_usd=90_000, ask_usd=120_000))

    assert asked == (ask if kept else None)


@pytest.mark.parametrize(
    ("ask", "high", "kept"),
    [
        (360_000, None, True),
        (360_001, None, False),
        (1_200_000, None, False),
        (1_200_000, 1_500_000, False),  # the reply writes the posted top as well
    ],
)
def test_a_pay_ask_far_above_the_persons_own_is_left_out_whatever_the_reply_says_is_posted(
    ask: int, high: int | None, kept: bool
) -> None:
    rating = Rating(score=5, reason="A close match.", pay_ask=ask, posted_pay_high=high)

    asked = rating.ask_within(Pay(floor_usd=90_000, ask_usd=120_000))

    assert asked == (ask if kept else None)


def test_a_person_who_asks_for_nothing_gives_no_measure_of_an_ask() -> None:
    rating = Rating(score=5, reason="A close match.", pay_ask=95_000)
    assert rating.ask_within(Pay(floor_usd=0, ask_usd=0)) == 95_000


async def test_the_real_model_sends_the_key_the_model_id_the_effort_the_cap_and_the_schema() -> (
    None
):
    key = fake_key()
    with canned_anthropic(rating(4, "A close match for the profile.", **DETAILS)) as server:
        async with anthropic_model(key, base_url=server.url) as model:
            result = await model.ainvoke("Rate this.")

    assert result == Rating(score=4, reason="A close match for the profile.", **DETAILS)
    [request] = server.received
    assert request.path == "/v1/messages"
    assert request.headers["authorization"] == f"Bearer {key}"
    assert "x-api-key" not in request.headers
    body: dict[str, Any] = request.body
    assert body["model"] == CHECK_MODEL
    assert body["max_tokens"] == 5120
    assert body["thinking"] == {"type": "adaptive", "display": "omitted"}
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in body
    assert "tool_choice" not in body


# What Anthropic's API may refuse in a schema with a 400, which would stop every batch.
# Its page names the bounds of numbers and of arrays (read on 2026-12-25).
UNSUPPORTED = {"minimum", "maximum", "maxItems", "minLength", "maxLength", "default", "oneOf"}


def keywords(schema: object) -> set[str]:
    """Every key used anywhere in a schema, its properties' own names left out."""
    if isinstance(schema, list):
        return set().union(*map(keywords, schema))
    if not isinstance(schema, dict):
        return set()
    inner = schema.get("properties", {})
    rest = {key: value for key, value in schema.items() if key != "properties"}
    return set(rest).union(*map(keywords, rest.values()), *map(keywords, inner.values()))


async def test_the_schema_asks_for_every_field_in_a_form_the_api_takes() -> None:
    with canned_anthropic(rating(4, "A close match.")) as server:
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            await model.ainvoke("Rate this.")

    schema = server.received[0].body["output_config"]["format"]["schema"]
    fields = schema["properties"]
    # Required, so the model always answers each, a null where it has nothing to say.
    assert list(fields) == schema["required"] == ["score", "reason", *DETAILS]
    assert fields["fit"]["type"] == "integer"
    for lines in ("matches", "gaps"):
        assert fields[lines]["type"] == "array"
        assert fields[lines]["items"]["type"] == "string"
    nullable = [name for name, field in fields.items() if "anyOf" in field]
    assert nullable == [
        "pay_ask",
        "posted_pay_low",
        "posted_pay_high",
        "workplace",
        "office_days",
    ]
    assert fields["workplace"]["anyOf"][0]["enum"] == ["remote", "hybrid", "on-site"]
    assert all(field["description"] for field in fields.values())
    assert keywords(schema).isdisjoint(UNSUPPORTED)


@pytest.mark.parametrize(
    "reply",
    ['{"score": 7, "reason": "Too high."}', '{"score": 3, "reason": ""}', "not a rating at all"],
)
async def test_the_real_model_refuses_a_reply_that_is_not_a_valid_rating(reply: str) -> None:
    with canned_anthropic(message(reply)) as server, pytest.raises(OutputParserException):
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            await model.ainvoke("Rate this.")


async def test_the_real_model_lets_a_refusal_through_as_a_refusal() -> None:
    refused = message(None, stop_reason="refusal")
    with canned_anthropic(refused) as server, pytest.raises(ModelRefusalError):
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            await model.ainvoke("Rate this.")


# The parser mends unclosed JSON, so the first of these would read as a rating
# whose reason stops mid-word were the stop reason not checked.
@pytest.mark.parametrize(
    "text",
    ['{"score": 4, "reason": "A close mat', '{"score": 4, "rea', None],
    ids=["mid-reason", "mid-key", "no-text"],
)
async def test_the_real_model_tells_a_reply_cut_off_at_the_limit_from_an_unreadable_one(
    text: str | None,
) -> None:
    cut_off = message(text, stop_reason="max_tokens")
    with canned_anthropic(cut_off) as server, pytest.raises(RatingCutOff) as raised:
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            await model.ainvoke("Rate this.")
    assert str(raised.value) == ""  # it carries none of the reply
    assert raised.value.__cause__ is None and raised.value.__context__ is None


async def test_the_real_model_takes_a_whole_rating_that_stopped_at_the_limit() -> None:
    whole = message('{"score": 4, "reason": "A close match."}', stop_reason="max_tokens")
    with canned_anthropic(whole) as server:
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            result = await model.ainvoke("Rate this.")
    assert result == Rating(score=4, reason="A close match.")


async def test_the_real_model_refuses_a_whole_but_invalid_reply_at_the_limit_as_unreadable() -> (
    None
):
    invalid = message('{"score": 9, "reason": "Off the scale."}', stop_reason="max_tokens")
    with canned_anthropic(invalid) as server, pytest.raises(OutputParserException):
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            await model.ainvoke("Rate this.")


@pytest.mark.parametrize(
    "stop_reason", ["end_turn", "model_context_window_exceeded"], ids=["end-turn", "window"]
)
async def test_the_real_model_refuses_a_reply_that_is_not_whole_json_as_unreadable(
    stop_reason: str,
) -> None:
    # The parser would mend this into a rating with half a sentence for its reason.
    broken = message('{"score": 4, "reason": "A close ma', stop_reason=stop_reason)
    with canned_anthropic(broken) as server, pytest.raises(OutputParserException) as raised:
        async with anthropic_model(fake_key(), base_url=server.url) as model:
            await model.ainvoke("Rate this.")
    assert "A close ma" not in str(raised.value)  # it quotes none of the reply


def chat_model_of(model: object) -> BaseChatModel:
    """The chat model inside the factory's model: the runnable its first step binds as raw."""
    assert isinstance(model, RunnableSequence)
    assert isinstance(model.first, RunnableParallel)
    binding = model.first.steps__["raw"]
    assert isinstance(binding, RunnableBinding)
    assert isinstance(binding.bound, BaseChatModel)
    return binding.bound


async def test_the_real_model_shows_the_key_in_none_of_its_text_or_serialized_forms() -> None:
    key = fake_key()
    async with anthropic_model(key, base_url="http://127.0.0.1:9") as model:
        both = (model, chat_model_of(model))
        forms = [form for one in both for form in (repr(one), str(one), str(dumpd(one)))]
    assert [form for form in forms if key in form] == []


async def test_the_timeout_covers_every_token_at_the_slowest_speed_and_reading_the_input() -> None:
    # A rating that times out is passed over, or stops the batch, and records
    # nothing, so a limit raised without the timeout would ask for, and charge
    # for, the same posting on every run.
    for tokens_per_second, seconds in ((25, 234.8), (10, 542.0)):
        provider = replace(ANTHROPIC, slowest_tokens_per_second=tokens_per_second)
        async with rating_model(provider, fake_key(), base_url="http://127.0.0.1:9") as model:
            chat = chat_model_of(model)
        assert isinstance(chat, ChatAnthropic)
        assert chat.default_request_timeout == reply_seconds(provider) == seconds
    assert ANTHROPIC.slowest_tokens_per_second == 25
