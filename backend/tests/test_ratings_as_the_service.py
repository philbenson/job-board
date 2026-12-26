"""The measure and the service send the model the same thing for the same person and postings.

One file is measured and its rows are stored and scored, each through the real
client and a local server, and the requests are compared whole. So a change to
what one of them sends, with none to the other, fails here.
"""

import asyncio
import dataclasses
import inspect
import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from canned_anthropic import CannedAnthropic, canned_anthropic, rating
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine
from test_scoring_batch import SERVICE_KEY, add_person

from job_board.database import make_sessionmaker
from job_board.evaluation import command as evaluation_command
from job_board.evaluation.ratings.labeled_set import INVENTED
from job_board.functions import scoring as scoring_function
from job_board.models import PastedLink, Posting, SettingsBoard
from job_board.providers import anthropic
from job_board.scoring import command as scoring_command
from job_board.scoring.batch import score_person
from job_board.scoring.selection import ChosenPosting
from job_board.title_filters.checks import PostingHead
from job_board.title_filters.own_words import save_words

KEY = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
NEWEST = datetime(2026, 9, 1, tzinfo=UTC)
WORDS = ["retail"]
REMOTE = {"location": "Remote, United States", "content_html": "<p>Python services.</p>"}

# In the order the service picks them, so the two lists of requests can be compared as they
# stand: the pasted first. The profile is the invented set's.
RATED: list[dict[str, Any]] = [
    # Pasted, so rated though both the title and the place are outside the search,
    {
        "title": "Data Wrangler",
        "company_name": "Larkmoor Robotics",
        "location": "Berlin, Germany",
        "content_html": "<p>Tidy our logs.</p>",
        "pasted": True,
    },
    # and though the checks would drop the title.
    {"title": "Backend Engineer, Ruby", "company_name": "Osier Freight", "pasted": True, **REMOTE},
    # Every column a source can give.
    {
        "title": "Principal Software Engineer",
        "company_name": "Tidewrack Energy",
        "board": "tidewrackenergy",
        "location": "Providence, RI",
        "workplace": "hybrid",
        "pay_summary": "$195,000 - $240,000",
        "source_level": "Midweight",
        "content_html": "<p>Plan the grid.</p><ul><li>Python</li></ul>",
    },
    # As few as it can give, so the board's name stands in for the company's.
    {
        "title": "Platform Engineer",
        "board": "lanternstreettransit",
        "location": None,
        "content_html": None,
    },
]
NOT_RATED: list[dict[str, Any]] = [
    {"title": "Sales Manager", "company_name": "Fennimore Ledgers", **REMOTE},
    {"title": "Backend Engineer", "company_name": "Emberline Outfitters", **REMOTE}
    | {"location": "Seattle, WA", "workplace": "on-site"},
    {"title": "Retail Engineer, Platform Engineering", "company_name": "Pebblewick Books"} | REMOTE,
    {"title": "Backend Engineer, Apprentice", "company_name": "Marram Mutual", **REMOTE},
    {"title": "Backend Engineer, Ruby", "company_name": "Juniper Kettle", **REMOTE},
]


def profile() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(INVENTED.read_bytes())["profile"]
    return document


async def scored(database_url: str) -> None:
    """The rows stored as the fetcher and the pages would store them, and one batch scored."""
    engine = create_async_engine(database_url)
    try:
        person = await add_person(engine, profile(), key=KEY)
        sessions = make_sessionmaker(engine)
        columns = set(Posting.__table__.columns.keys())
        async with sessions() as session, session.begin():
            await save_words(session, person, WORDS)
            boards = {posting.get("board", "example") for posting in RATED + NOT_RATED}
            for board in boards:
                await session.execute(
                    insert(SettingsBoard).values(source="greenhouse", board=board)
                )
            for number, posting in enumerate(RATED + NOT_RATED):
                named = {"source": "greenhouse", "external_id": str(number)}
                named["board"] = posting.get("board", "example")
                published = NEWEST - timedelta(days=number)
                await session.execute(
                    insert(Posting).values(
                        **{name: value for name, value in posting.items() if name in columns}
                        | named,
                        url="https://boards.example.com/1",
                        first_published_at=published,
                        first_seen_at=NEWEST,
                        last_seen_at=NEWEST,
                    )
                )
                if posting.get("pasted"):
                    await session.execute(insert(PastedLink).values(person_id=person, **named))
        result = await score_person(
            engine, sessions, person, service_key=SERVICE_KEY, model_factory=None
        )
        assert (result.end, result.rated) == ("finished", len(RATED))
    finally:
        await engine.dispose()


def sent(server: CannedAnthropic) -> list[tuple[str, dict[str, Any], dict[str, str]]]:
    """Each request whole: where it went, its body, and the client's headers with its timeout."""
    return [
        (each.path, each.body, {k: v for k, v in each.headers.items() if k != "content-length"})
        for each in server.received
    ]


def test_the_measure_sends_what_the_service_sends(
    module_database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # where no .env names another key
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    file = tmp_path / "labels.json"
    postings = [{**posting, "label": 3} for posting in RATED + NOT_RATED]
    file.write_text(
        json.dumps({"profile": profile(), "filter_words": {"words": WORDS}, "postings": postings})
    )
    with canned_anthropic(rating(3, "In the middle.", fit=50)) as server:
        # The one thing the tests change of the real model, for both alike.
        monkeypatch.setattr(anthropic, "ANTHROPIC_API", server.url)
        asyncio.run(scored(module_database_url))
        by_the_service = sent(server)
        server.received.clear()
        arguments = ["ratings", str(file)]
        assert evaluation_command.main(arguments) == evaluation_command.EXIT_FINISHED
        by_the_measure = sent(server)
    assert len(by_the_service) == len(RATED)
    assert by_the_measure == by_the_service


def test_both_ask_the_model_as_one_function_sets_it_up() -> None:
    # Without a factory each asks the real model, as the test above compares them.
    for entry, name in (
        (scoring_command.main, "model_factory"),
        (scoring_function.handler, "model_factory"),
        (evaluation_command.main, "rating_model_factory"),
    ):
        assert inspect.signature(entry).parameters[name].default is None


@pytest.mark.parametrize("row", [ChosenPosting, PostingHead])
def test_a_column_the_service_comes_to_read_cannot_be_left_out_of_the_measure(
    row: type[ChosenPosting | PostingHead],
) -> None:
    # With a default, the measure would go on without it and say nothing.
    for column in dataclasses.fields(row):
        assert column.default is dataclasses.MISSING, column.name
        assert column.default_factory is dataclasses.MISSING, column.name
