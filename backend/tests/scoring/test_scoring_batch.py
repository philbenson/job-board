"""One person's batch on a fake model: which postings it rates, what it keeps and when it stops."""

import logging
from collections.abc import Callable
from contextlib import nullcontext
from datetime import timedelta
from typing import Any

import anthropic
import httpx2
import pytest
import table_rows
from canned_anthropic import canned_anthropic, message, rating
from langchain_core.exceptions import ModelRefusalError
from langchain_core.language_models import LanguageModelInput
from langchain_core.runnables import RunnableLambda
from planted_batches import (
    SERVICE_KEY,
    START,
    TITLES,
    WHOLE_PROFILE,
    a_day_later,
    add_person,
    add_posting,
    add_postings,
    failure_of,
    new_key,
    scores_of,
    unrated_of,
)
from planted_batches import engine as engine
from planted_jobs import Jobs
from scripted_ratings import (
    GOOD,
    UNREADABLE,
    ByCompany,
    Fake,
    connection_error,
    rating_error,
    real,
    run,
)
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.database import make_sessionmaker
from job_board.leads.listing import leads_found
from job_board.leads.search_request import LeadSearch
from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.sealing import seal
from job_board.postings import reading
from job_board.postings.reading import ChosenPosting
from job_board.providers.anthropic import MODEL as CHECK_MODEL
from job_board.providers.failed_requests import UnreadableReply
from job_board.scoring import batch
from job_board.scoring.batch import BATCH_SIZE, BatchResult
from job_board.scoring.model import Rating, RatingModel
from job_board.scoring.who_is_scored import eligible_people


async def test_rates_the_newest_open_unscored_postings_up_to_the_batch_size(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    later = START + timedelta(days=1)
    expected: list[int] = []
    # Published newest first; ties on publishing broken by first seen, then by id.
    for day in range(BATCH_SIZE - 6, 0, -1):
        expected.append(await add_posting(engine, published=START + timedelta(days=day)))
    tied_seen_later = await add_posting(engine, published=START, seen=later)
    tied_both = [await add_posting(engine, published=START, seen=START) for _ in range(2)]
    expected += [tied_seen_later, *reversed(tied_both)]
    # Those with no date of publishing come after, newest first seen first.
    undated_older = await add_posting(engine, published=None, seen=START)
    undated_newer = await add_posting(engine, published=None, seen=later)
    expected += [undated_newer, undated_older]
    assert len(expected) == BATCH_SIZE - 1
    overflow = await add_posting(engine, published=None, seen=START - timedelta(days=1))
    left_over = await add_posting(engine, published=None, seen=START - timedelta(days=2))
    expected.append(overflow)
    await add_posting(engine, published=START + timedelta(days=99), closed=True)

    result = await run(engine, person, Fake(GOOD))
    assert result == BatchResult(person, rated=BATCH_SIZE, unreadable=0, end="finished")
    assert [posting for posting, _, _ in await scores_of(engine, person)] == expected

    again = await run(engine, person, Fake(GOOD))
    assert again.rated == 1
    assert [posting for posting, _, _ in await scores_of(engine, person)][-1] == left_over


async def test_rates_nothing_twice_unreadable_replies_included(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    for _ in range(3):
        await add_posting(engine)
    first = await run(engine, person, Fake(GOOD, UNREADABLE, ModelRefusalError()))
    assert (first.rated, first.unreadable, first.end) == (1, 2, "finished")

    fake = Fake(GOOD)
    second = await run(engine, person, fake)
    assert (second.rated, second.unreadable, second.end) == (0, 0, "finished")
    assert fake.calls == 0
    assert fake.keys == []  # no postings, so no model is built


async def test_a_posting_dropped_by_its_title_costs_no_model_call(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    intern = await add_posting(engine, title="Software Engineer Intern")
    fake = Fake(GOOD)

    only_dropped = await run(engine, person, fake)
    assert (only_dropped.rated, only_dropped.end) == (0, "finished")
    assert fake.keys == []

    kept = await add_posting(engine)
    assert (await run(engine, person, fake)).rated == 1
    assert fake.calls == 1
    assert [posting for posting, _, _ in await scores_of(engine, person)] == [kept]
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT person_id, posting_id, kind, word FROM dropped_postings")
        )
        assert [tuple(row) for row in rows] == [(person, intern, "level", "intern")]


async def test_the_level_a_source_tags_a_posting_with_keeps_none_from_being_rated(
    engine: AsyncEngine,
) -> None:
    # The tag is often wrong, so it is the model's to weigh: no search, check or
    # count may read it. The person wants staff work.
    person = await add_person(engine)
    alike = {await add_posting(engine, level=tag) for tag in ("Entry-Level", "Executive")}

    result = await run(engine, person, Fake(GOOD))

    assert result == BatchResult(person, rated=2, unreadable=0, end="finished")
    assert {posting for posting, _, _ in await scores_of(engine, person)} == alike


async def test_another_persons_scores_do_not_count_as_this_persons(engine: AsyncEngine) -> None:
    first, second = await add_person(engine), await add_person(engine)
    await add_posting(engine)
    await run(engine, first, Fake(GOOD))
    assert (await run(engine, second, Fake(GOOD))).rated == 1


async def test_keeps_a_rating_and_an_unreadable_reply(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    first, second = await add_posting(engine), await add_posting(engine, seen=START - timedelta(1))
    result = await run(engine, person, Fake(Rating(score=5, reason="Exact."), UNREADABLE))
    assert result == BatchResult(person, rated=1, unreadable=1, end="finished")
    assert await scores_of(engine, person) == [(first, "scored", 5), (second, "unreadable", None)]


DETAILS: dict[str, Any] = {
    "fit": 82,
    "matches": ["Five years of Go"],
    "gaps": ["No Kubernetes"],
    "pay_ask": 190_000,
    "posted_pay_low": 160_000,
    "posted_pay_high": 200_000,
    "workplace": "hybrid",
    "office_days": 2,
}


async def details_by_posting(engine: AsyncEngine, person: int) -> dict[int, dict[str, Any]]:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text(f"SELECT posting_id, {', '.join(DETAILS)} FROM scores WHERE person_id = :person"),
            {"person": person},
        )
        return {posting: dict(zip(DETAILS, rest, strict=True)) for posting, *rest in rows}


async def test_stores_every_detail_of_a_rating_and_none_of_an_unreadable_reply(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine, WHOLE_PROFILE)
    first, second, third = [
        await add_posting(engine, seen=START - timedelta(days=age)) for age in range(3)
    ]
    bare: dict[str, Any] = {**dict.fromkeys(DETAILS), "matches": [], "gaps": []}
    replies = rating(4, "Close.", **DETAILS), message("five"), rating(3, "Fair.", **bare)
    with canned_anthropic(*replies) as server:
        await run(engine, person, real(server.url))

    assert await details_by_posting(engine, person) == {
        first: DETAILS,
        second: dict.fromkeys(DETAILS),
        third: bare,
    }


@pytest.mark.parametrize(
    ("document", "ask", "logged"),
    [(WHOLE_PROFILE, 149_999, True), (WHOLE_PROFILE, 200_001, True), (TITLES, 190_000, False)],
    ids=["below-the-floor", "above-the-posted-top", "no-pay-given"],
)
async def test_leaves_out_only_a_pay_ask_the_person_could_not_use(
    engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
    document: dict[str, Any],
    ask: int,
    logged: bool,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    person = await add_person(engine, document)
    posting = await add_posting(engine)
    with canned_anthropic(rating(4, "Close.", **{**DETAILS, "pay_ask": ask})) as server:
        result = await run(engine, person, real(server.url))

    assert result == BatchResult(person, rated=1, unreadable=0, end="finished")
    assert await details_by_posting(engine, person) == {posting: {**DETAILS, "pay_ask": None}}
    left_out = (
        f"person {person}, posting {posting}: pay ask left out, "
        "below the person's floor, above the top of the posted pay or far above their own ask"
    )
    assert (left_out in caplog.messages) == logged
    assert str(ask) not in caplog.text


async def test_records_nothing_more_for_a_posting_scored_while_its_rating_was_asked(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    posting = await add_posting(engine)

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO scores (person_id, posting_id, outcome, model) "
                        "VALUES (:person, :posting, 'unreadable', :model)"
                    ),
                    {"person": person, "posting": posting, "model": CHECK_MODEL},
                )
            return GOOD

        return nullcontext(RunnableLambda(answer))

    result = await run(engine, person, factory)
    assert result.end == "finished"
    assert await scores_of(engine, person) == [(posting, "unreadable", None)]


async def test_records_a_reason_holding_a_nul_as_unreadable_and_goes_on(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    first, second = await add_posting(engine), await add_posting(engine, seen=START - timedelta(1))
    with canned_anthropic(rating(3, "Fine\u0000"), rating(4, "A close match.")) as server:
        result = await run(engine, person, real(server.url))

    assert result == BatchResult(person, rated=1, unreadable=1, end="finished")
    assert await scores_of(engine, person) == [(first, "unreadable", None), (second, "scored", 4)]
    assert len(server.received) == 2


@pytest.mark.parametrize(
    ("text", "quoted"),
    [
        ('{"score": 4, "reason": "Cut short in the mid', "Cut short"),
        ('{"score": 4, "reason": "Wants {Go}', "Wants"),  # cut just after a brace
    ],
    ids=["mid-reason", "after-a-brace"],
)
async def test_records_a_reply_cut_off_at_the_limit_as_unreadable_logs_it_and_goes_on(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, text: str, quoted: str
) -> None:
    caplog.set_level(logging.DEBUG)
    # A service built earlier in the run sets its own loggers to info, dropping their debug lines.
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    person = await add_person(engine)
    first, second, third = [
        await add_posting(engine, seen=START - timedelta(days=age)) for age in range(3)
    ]
    cut_off = message(text, stop_reason="max_tokens")
    with canned_anthropic(rating(5, "Exact."), cut_off, rating(2, "A different field.")) as server:
        result = await run(engine, person, real(server.url))

    assert result == BatchResult(person, rated=2, unreadable=1, end="finished")
    assert await scores_of(engine, person) == [
        (first, "scored", 5),
        (second, "unreadable", None),
        (third, "scored", 2),
    ]
    assert len(server.received) == 3
    ours = [
        record
        for record in caplog.records
        if record.name.startswith("job_board.scoring") and record.levelno >= logging.INFO
    ]
    assert [(record.levelno, record.getMessage()) for record in ours] == [
        (logging.WARNING, f"person {person}, posting {second}: reply cut off"),
        (logging.INFO, f"person {person}: 2 rated, 1 unreadable, finished"),
    ]
    assert quoted not in caplog.text


async def test_stops_when_none_of_the_first_five_replies_holds_a_rating(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    await add_postings(engine, BATCH_SIZE)
    fake = Fake(UNREADABLE)
    result = await run(engine, person, fake)
    assert result == BatchResult(
        person, rated=0, unreadable=5, end="stopped", reason="unusable-replies"
    )
    assert fake.calls == len(await scores_of(engine, person)) == 5
    assert caplog.records[-1].levelno == logging.WARNING


async def test_one_rating_among_the_first_five_replies_lets_a_batch_finish(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    await add_postings(engine, BATCH_SIZE)
    fake = Fake(UNREADABLE, UNREADABLE, UNREADABLE, UNREADABLE, GOOD, UNREADABLE)
    result = await run(engine, person, fake)
    assert result == BatchResult(person, rated=1, unreadable=BATCH_SIZE - 1, end="finished")


@pytest.mark.parametrize(
    ("status", "failure"),
    [(401, "rejected"), (403, "not-permitted"), (402, "no-credit")],
)
async def test_marks_the_key_and_stops_when_anthropic_refuses_it(
    engine: AsyncEngine, status: int, failure: str
) -> None:
    person = await add_person(engine)
    postings = [await add_posting(engine, seen=START - timedelta(n)) for n in range(4)]
    fake = Fake(GOOD, UNREADABLE, rating_error(status), GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(person, rated=1, unreadable=1, end="stopped", reason=failure)
    assert fake.calls == 3
    assert await scores_of(engine, person) == [
        (postings[0], "scored", 4),
        (postings[1], "unreadable", None),
    ]
    assert await failure_of(engine, person) == (failure, True)
    assert await unrated_of(engine, person) == []  # it cost nothing
    async with make_sessionmaker(engine)() as session:
        assert person not in await eligible_people(session)


@pytest.mark.parametrize(
    ("error_of", "reason"),
    [
        (lambda: rating_error(429), "rate-limited"),
        (lambda: rating_error(500), "server-error"),
        (lambda: rating_error(529), "server-error"),
        (lambda: rating_error(408), "timed-out"),
        (lambda: connection_error(anthropic.APIConnectionError), "connection-error"),
        (lambda: connection_error(anthropic.APITimeoutError), "timed-out"),
        (lambda: rating_error(404), "model-not-found"),
    ],
    ids=["429", "500", "529", "408", "connection", "timeout", "404"],
)
async def test_stops_and_leaves_the_posting_for_the_next_run_when_the_request_fails(
    engine: AsyncEngine, error_of: Callable[[], Exception], reason: str
) -> None:
    person = await add_person(engine)
    first, second = await add_posting(engine), await add_posting(engine, seen=START - timedelta(1))
    result = await run(engine, person, Fake(GOOD, error_of()))

    assert result == BatchResult(person, rated=1, unreadable=0, end="stopped", reason=reason)
    assert await scores_of(engine, person) == [(first, "scored", 4)]
    assert await failure_of(engine, person) == (None, False)

    # What may be the posting's own fault waits a day, so that it cannot keep the others
    # waiting for ever; the rest is tried again at once. A refusal cost nothing.
    waits = reason in ("server-error", "timed-out")
    counted = waits or reason == "connection-error"
    assert await unrated_of(engine, person) == ([(second, reason, waits)] if counted else [])
    if waits:
        assert (await run(engine, person, Fake(GOOD))).rated == 0
        await a_day_later(engine)
    assert (await run(engine, person, Fake(GOOD))).rated == 1
    assert await scores_of(engine, person) == [(first, "scored", 4), (second, "scored", 4)]


@pytest.mark.parametrize("status", [400, 413, 422])
async def test_passes_over_one_posting_the_service_refuses_and_rates_the_rest(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    caplog.set_level(logging.INFO)
    person = await add_person(engine)
    postings = [await add_posting(engine, seen=START - timedelta(n)) for n in range(3)]
    fake = Fake(rating_error(status), GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(person, rated=2, unreadable=0, end="finished", refused=1)
    assert not result.failed
    assert fake.calls == 3
    # The one passed over has no answer in its place, and waits a day.
    assert await scores_of(engine, person) == [
        (postings[1], "scored", 4),
        (postings[2], "scored", 4),
    ]
    assert await failure_of(engine, person) == (None, False)
    said = [r for r in caplog.records if r.getMessage().startswith(f"person {person}")]
    assert [(r.levelno, r.getMessage()) for r in said] == [
        (
            logging.WARNING,
            f"person {person}, posting {postings[0]}: passed over: refused-{status}",
        ),
        (logging.INFO, f"person {person}: 2 rated, 0 unreadable, 1 refused, finished"),
    ]
    assert await unrated_of(engine, person) == [(postings[0], f"refused-{status}", True)]


async def test_stops_at_a_second_refusal_in_a_row_and_not_at_one_after_an_answer(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    postings = [await add_posting(engine, seen=START - timedelta(n)) for n in range(6)]
    fake = Fake(rating_error(400), GOOD, rating_error(413), rating_error(400), GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(
        person, rated=1, unreadable=0, end="stopped", reason="refused-400", refused=2
    )
    assert result.failed
    assert fake.calls == 4
    assert await scores_of(engine, person) == [(postings[1], "scored", 4)]
    # The one the batch stopped on waits as well, or the next would stop there again.
    assert await unrated_of(engine, person) == [
        (postings[0], "refused-400", True),
        (postings[2], "refused-413", True),
        (postings[3], "refused-400", True),
    ]
    assert await failure_of(engine, person) == (None, False)


@pytest.mark.parametrize(
    ("always", "stopped"),
    [
        (rating_error(400), "refused-400"),
        (connection_error(anthropic.APITimeoutError), "timed-out"),
    ],
    ids=["refused", "never answered"],
)
@pytest.mark.parametrize("apart", [False, True], ids=["side by side", "apart"])
async def test_two_postings_that_never_get_a_rating_keep_no_other_waiting(
    engine: AsyncEngine, always: Exception, stopped: str, apart: bool
) -> None:
    person = await add_person(engine)
    for place, company in enumerate(["First Bad", "Sound", "Second Bad"]):
        behind = 3 if company == "Sound" and not apart else place
        await add_posting(engine, company=company, seen=START - timedelta(behind))
    await add_postings(engine, BATCH_SIZE + 10)
    fake = ByCompany(**{"First Bad": always, "Second Bad": always})

    first = await run(engine, person, fake)
    if apart and stopped == "refused-400":
        assert (first.end, first.rated, first.refused) == ("finished", BATCH_SIZE - 2, 2)
    else:
        assert (first.end, first.reason) == ("stopped", stopped)
    assert (await run(engine, person, fake)).rated >= 13  # all that is left, or a whole batch

    # They come back by themselves, and only once a day.
    await a_day_later(engine)
    await run(engine, person, fake)
    assert [waits for _, _, waits in await unrated_of(engine, person)] == [True, True]


@pytest.mark.parametrize("fails", ["its text", "its request"])
async def test_a_posting_that_fails_in_an_unforeseen_way_keeps_no_other_waiting(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, fails: str
) -> None:
    person = await add_person(engine)
    bad = await add_posting(engine, company="First Bad")
    await add_postings(engine, 3)
    fake = ByCompany() if fails == "its text" else ByCompany(**{"First Bad": RuntimeError("no")})
    text_of = reading.text_to_rate

    def text_to_rate(posting: ChosenPosting) -> str:
        if posting.id == bad:
            raise RuntimeError("no")
        return text_of(posting)

    if fails == "its text":
        monkeypatch.setattr(batch, "text_to_rate", text_to_rate)

    first = await run(engine, person, fake)
    assert (first.end, first.reason) == ("stopped", "unexpected: RuntimeError")
    assert fake.calls == (0 if fails == "its text" else 1)
    assert await unrated_of(engine, person) == [(bad, "unexpected: RuntimeError", True)]
    second = await run(engine, person, fake)
    assert (second.end, second.rated) == ("finished", 3)


async def test_a_posting_at_which_the_client_fails_in_an_unforeseen_way_keeps_no_other_waiting(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    bad = await add_posting(engine, company="First Bad")
    await add_posting(engine, company="Sound", seen=START - timedelta(1))
    answer = httpx2.Response(200, request=rating_error(500).request)
    fake = ByCompany(**{"First Bad": anthropic.APIResponseValidationError(answer, body=None)})

    first = await run(engine, person, fake)
    assert (first.end, first.reason) == ("stopped", "unexpected: APIResponseValidationError")
    second = await run(engine, person, fake)
    assert (second.end, second.rated) == ("finished", 1)
    assert await unrated_of(engine, person) == [
        (bad, "unexpected: APIResponseValidationError", True)
    ]


@pytest.mark.parametrize(
    ("error_of", "reason"),
    [
        (lambda: connection_error(anthropic.APITimeoutError), "timed-out"),
        (lambda: rating_error(500), "server-error"),
        (lambda: UnreadableReply("TypeError"), "unreadable-reply"),
    ],
    ids=["timeout", "500", "unreadable"],
)
async def test_passes_over_one_posting_with_no_answer_once_the_next_is_answered(
    engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
    error_of: Callable[[], Exception],
    reason: str,
) -> None:
    caplog.set_level(logging.INFO)
    person = await add_person(engine)
    postings = [await add_posting(engine, seen=START - timedelta(n)) for n in range(3)]
    result = await run(engine, person, Fake(error_of(), GOOD))

    assert result == BatchResult(person, rated=2, unreadable=0, end="finished")
    assert await scores_of(engine, person) == [
        (postings[1], "scored", 4),
        (postings[2], "scored", 4),
    ]
    said = [r for r in caplog.records if r.getMessage().startswith(f"person {person}")]
    assert [(r.levelno, r.getMessage()) for r in said] == [
        (logging.WARNING, f"person {person}, posting {postings[0]}: passed over: {reason}"),
        (logging.INFO, f"person {person}: 2 rated, 0 unreadable, finished"),
    ]


async def test_a_refusal_is_an_answer_and_is_passed_over_beside_one_with_no_answer(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    postings = [await add_posting(engine, seen=START - timedelta(n)) for n in range(3)]
    late = connection_error(anthropic.APITimeoutError)
    assert (await run(engine, person, Fake(late, rating_error(400), GOOD))) == BatchResult(
        person, rated=1, unreadable=0, end="finished", refused=1
    )
    assert await scores_of(engine, person) == [(postings[2], "scored", 4)]
    # The refusal alone shows that the provider was there.
    await a_day_later(engine)
    assert (await run(engine, person, Fake(late, rating_error(400)))).end == "finished"


async def test_stops_at_a_lost_connection_which_would_meet_every_posting(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    await add_postings(engine, 2)
    fake = Fake(connection_error(anthropic.APIConnectionError), GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(person, 0, 0, "stopped", "connection-error")
    assert fake.calls == 1


@pytest.mark.parametrize(
    ("then", "reason"),
    [
        (lambda: connection_error(anthropic.APITimeoutError), "timed-out"),
        (lambda: rating_error(529), "server-error"),
        (lambda: connection_error(anthropic.APIConnectionError), "connection-error"),
        (lambda: rating_error(429), "rate-limited"),
    ],
    ids=["timeout", "529", "connection", "429"],
)
async def test_stops_when_the_request_after_one_with_no_answer_fails_too(
    engine: AsyncEngine, then: Callable[[], Exception], reason: str
) -> None:
    person = await add_person(engine)
    await add_postings(engine, 4)
    fake = Fake(connection_error(anthropic.APITimeoutError), then(), GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(person, rated=0, unreadable=0, end="stopped", reason=reason)
    assert fake.calls == 2


async def test_stops_at_a_second_posting_with_no_answer_in_one_batch(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_postings(engine, 4)
    late = connection_error(anthropic.APITimeoutError)
    fake = Fake(late, GOOD, late, GOOD)  # each may be paid for, with nothing to show
    result = await run(engine, person, fake)

    assert result == BatchResult(person, rated=1, unreadable=0, end="stopped", reason="timed-out")
    assert fake.calls == 3


@pytest.mark.parametrize(
    "then",
    [rating_error(500), connection_error(anthropic.APITimeoutError)],
    ids=["500", "timeout"],
)
async def test_an_unreadable_reply_is_the_reason_of_the_stop_it_leads_to(
    engine: AsyncEngine, then: Exception
) -> None:
    # A stop for either is left to the next dispatch, which could read the reply no better. An
    # unreadable reply fails the run, so somebody hears of it.
    person = await add_person(engine)
    await add_postings(engine, 3)
    unreadable = UnreadableReply("TypeError")
    result = await run(engine, person, Fake(unreadable, then))
    assert result == BatchResult(person, 0, 0, "stopped", "unreadable-reply")
    # One answered in between shows that replies can be read.
    await a_day_later(engine)
    assert (await run(engine, person, Fake(unreadable, GOOD, then))).reason != "unreadable-reply"


async def test_does_not_mark_a_key_saved_again_while_the_batch_ran(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_posting(engine)

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            async with engine.begin() as connection:
                await connection.execute(
                    text("UPDATE model_keys SET sealed_key = :sealed WHERE person_id = :person"),
                    {
                        "person": person,
                        "sealed": seal(new_key(), person, "anthropic", service_key=SERVICE_KEY),
                    },
                )
            raise rating_error(401)

        return nullcontext(RunnableLambda(answer))

    result = await run(engine, person, factory)
    assert (result.end, result.reason) == ("stopped", "rejected")
    assert await failure_of(engine, person) == (None, False)


async def test_a_batch_opens_one_model_and_closes_it_however_it_ends(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_postings(engine, 5)
    for fake, ended in (
        (Fake(GOOD, GOOD, connection_error(anthropic.APIConnectionError)), "connection-error"),
        (Fake(RuntimeError("quoting a key")), "unexpected: RuntimeError"),
        (Fake(GOOD), None),
    ):
        assert (await run(engine, person, fake)).reason == ended
        assert (fake.openings.times, fake.openings.still_open) == (1, 0)


async def test_holds_no_transaction_open_while_the_model_answers(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    probe = create_engine(module_database_url, isolation_level="AUTOCOMMIT")
    seen: list[int] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            with probe.connect() as connection:
                seen.append(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname = "
                            "current_database() AND state LIKE 'idle in transaction%'"
                        )
                    ).scalar_one()
                )
            return GOOD

        return nullcontext(RunnableLambda(answer))

    await run(engine, person, factory)
    probe.dispose()
    assert seen == [0, 0]


async def test_writes_down_each_answer_before_it_asks_for_the_next(engine: AsyncEngine) -> None:
    """So a run that is killed between two requests forgets none that it may have paid for."""
    person = await add_person(engine)
    refused, rated, unreadable, unanswered, _ = [
        await add_posting(engine, seen=START - timedelta(n)) for n in range(5)
    ]
    replies = iter([rating_error(400), GOOD, UNREADABLE, rating_error(500), GOOD])
    written: list[object] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> object:
            written.append((await unrated_of(engine, person), await scores_of(engine, person)))
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

        return nullcontext(RunnableLambda(answer))

    await run(engine, person, factory)
    refusal, silence = (refused, "refused-400", True), (unanswered, "server-error", True)
    good, bad = (rated, "scored", 4), (unreadable, "unreadable", None)
    assert written == [
        ([], []),
        ([refusal], []),
        ([refusal], [good]),
        ([refusal], [good, bad]),
        ([refusal, silence], [good, bad]),
    ]


def remove_posting(database_url: str, posting: int) -> None:
    table_rows.run(database_url, "DELETE FROM postings WHERE id = :id", id=posting)


async def test_a_job_removed_or_corrected_before_its_turn_is_not_sent_or_is_sent_as_it_reads_now(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    first, removed, corrected, last = [
        await add_posting(engine, seen=START - timedelta(n), company=f"Company {n}")
        for n in range(4)
    ]
    sent: list[str] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            if not sent:
                remove_posting(module_database_url, removed)
                table_rows.run(
                    module_database_url,
                    "UPDATE postings SET company_name = 'Quillfeather' WHERE id = :id",
                    id=corrected,
                )
            sent.append(str(messages))
            return GOOD

        return nullcontext(RunnableLambda(answer))

    result = await run(engine, person, factory)
    assert (result.end, result.rated) == ("finished", 3)
    assert await scores_of(engine, person) == [
        (posting, "scored", 4) for posting in (first, corrected, last)
    ]
    companies = ("Company 0", "Company 1", "Company 2", "Quillfeather", "Company 3")
    assert [[name for name in companies if name in text] for text in sent] == [
        ["Company 0"],
        ["Quillfeather"],
        ["Company 3"],
    ]


async def test_a_lead_says_that_its_job_was_corrected_while_the_model_answered(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    corrected = await Jobs(engine).added(person)
    left_alone = await add_posting(engine)

    def correct() -> None:
        if fake.calls == 1:  # the added job goes first, and a later correction would show anyway
            table_rows.run(
                module_database_url,
                "UPDATE postings SET title = 'Lead Engineer', "
                "source_updated_at = clock_timestamp() WHERE id = :job",
                job=corrected,
            )

    fake = Fake(GOOD, meanwhile=correct)
    await run(engine, person, fake)
    async with make_sessionmaker(engine)() as session:
        found = await leads_found(session, person, LeadSearch())
    assert {lead.posting_id: lead.changed_since_rated for lead in found.leads} == {
        corrected: True,
        left_alone: False,
    }


NO_TEXT = "UPDATE postings SET content_html = NULL WHERE id = :job"
CLOSED = "UPDATE postings SET closed_at = now() WHERE id = :job"
MARKED = (
    "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
    "VALUES (:person, :job, 'passed', '{}') ON CONFLICT DO NOTHING"
)
WITH_THE_WORDS_OF_THE_FIRST = (
    "UPDATE postings SET title = first.title, company_name = first.company_name, "
    "location = first.location FROM postings first "
    "WHERE postings.id = :job AND first.id = :first"
)


@pytest.mark.parametrize(
    ("added_by_the_person", "meanwhile"),
    [
        pytest.param(True, NO_TEXT, id="an added job whose text is taken away"),
        pytest.param(True, CLOSED, id="an added job that is closed"),
        pytest.param(True, MARKED, id="an added job that is marked"),
        pytest.param(True, WITH_THE_WORDS_OF_THE_FIRST, id="an added job that is now a rated one"),
        pytest.param(False, CLOSED, id="a board's that is closed"),
        pytest.param(False, MARKED, id="a board's that is marked"),
        pytest.param(False, WITH_THE_WORDS_OF_THE_FIRST, id="a board's that is now a rated one"),
    ],
)
async def test_a_job_that_is_no_longer_left_to_rate_at_its_turn_is_not_paid_for(
    engine: AsyncEngine, module_database_url: str, added_by_the_person: bool, meanwhile: str
) -> None:
    person = await add_person(engine)
    first, last = [
        await add_posting(engine, seen=START - timedelta(n), company=f"Company {n}") for n in (0, 9)
    ]
    jobs = Jobs(engine)
    await jobs.link(person, first)  # or the added job, which was asked for, would go before it
    before = START - timedelta(1)
    job = await (
        jobs.added(person, found=before)
        if added_by_the_person
        else add_posting(engine, seen=before, board="elsewhere")
    )

    def change() -> None:
        table_rows.run(module_database_url, meanwhile, person=person, job=job, first=first)

    fake = Fake(GOOD, meanwhile=change)
    result = await run(engine, person, fake)
    assert await scores_of(engine, person) == [(one, "scored", 4) for one in (first, last)]
    assert (result.end, result.rated, result.unreadable, fake.calls) == ("finished", 2, 0, 2)
    assert await unrated_of(engine, person) == []


@pytest.mark.parametrize(
    "reply", [GOOD, UNREADABLE, rating_error(500)], ids=["rated", "unreadable", "no answer"]
)
async def test_a_job_removed_while_its_rating_was_asked_keeps_no_other_from_being_rated(
    engine: AsyncEngine, module_database_url: str, reply: object
) -> None:
    person = await add_person(engine)
    removed, last = [await add_posting(engine, seen=START - timedelta(n)) for n in range(2)]
    fake = Fake(reply, GOOD, meanwhile=lambda: remove_posting(module_database_url, removed))
    result = await run(engine, person, fake)
    assert (result.end, fake.calls) == ("finished", 2)
    assert await scores_of(engine, person) == [(last, "scored", 4)]
    assert await unrated_of(engine, person) == []
