"""The jobs that a person added and nobody has rated, among the leads that were."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from planted_leads import START, Planted, Reader, client_for


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def search(planted: Planted, reader: Reader, **asked: Any) -> list[dict[str, Any]]:
    """The first page, which holds them all."""
    async with client_for(planted.database_url) as client:
        response = await client.post("/leads/search", json=asked, headers=reader.headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == len(body["leads"])
    leads: list[dict[str, Any]] = body["leads"]
    return leads


async def found(planted: Planted, reader: Reader, **asked: Any) -> list[int]:
    return [lead["posting_id"] for lead in await search(planted, reader, **asked)]


def rated(planted: Planted, reader: Reader, score: int, *, pay: int | None = None) -> int:
    posting = planted.posting(title=f"Keeper of Lamp {len(planted.postings)}")
    planted.score(reader, posting, score=score, posted_pay_high=pay)
    return posting


def added(planted: Planted, reader: Reader, said: dict[str, Any], **posting: Any) -> int:
    """A job of the reader's own with no text, and what they keep beside it."""
    title = f"Keeper of Lamp {len(planted.postings)}"
    made = planted.posting(**{"title": title, "owner": reader, "content": None, **posting})
    if said:
        planted.note(reader, made, **said)
    return made


async def test_a_job_that_nobody_rated_says_so_and_what_the_person_says_of_it(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    said = {"own_fit": 4, "still_weighing": "The move.", "posted_pay_high": 200_000}
    job = added(planted, reader, said, workplace="hybrid")

    [lead] = await search(planted, reader)

    assert await search(planted, someone) == []
    assert (lead["posting_id"], lead["source"], lead["workplace"]) == (job, "own", "hybrid")
    assert (lead["own_fit"], lead["still_weighing"], lead["noted"]) == (4, "The move.", True)
    of_a_rating = ("score", "reason", "scored_at", "fit", "matches", "gaps", "pay_ask")
    assert {lead[name] for name in of_a_rating} == {None}
    # The pay is their own word, which the note says and a lead does not.
    assert (lead["posted_pay_low"], lead["posted_pay_high"]) == (None, None)
    assert lead["changed_since_rated"] is False


async def test_it_stands_by_the_persons_own_fit_among_the_scores(planted: Planted) -> None:
    reader = planted.person()
    five, three, one = [rated(planted, reader, score) for score in (5, 3, 1)]
    four, unsaid, lowest = (
        added(planted, reader, {"own_fit": 4}),
        added(planted, reader, {}),
        added(planted, reader, {"own_fit": 1}, published=START - timedelta(days=1)),
    )

    # With neither a score nor a fit it ranks as one that scored 3, and comes after it, though
    # the later of two that are level comes first.
    assert await found(planted, reader) == [five, four, three, unsaid, one, lowest]


async def test_the_highest_pay_first_goes_by_the_pay_that_the_person_noted(
    planted: Planted,
) -> None:
    reader = planted.person()
    high, low = rated(planted, reader, 2, pay=200_000), rated(planted, reader, 5, pay=90_000)
    noted = added(planted, reader, {"posted_pay_low": 150_000})
    least = added(planted, reader, {"posted_pay_low": 1, "posted_pay_high": 80_000})
    unsaid = added(planted, reader, {"own_fit": 5, "pay_to_ask": 300_000})
    # What was read in its text goes before what the person noted.
    planted.note(reader, low, posted_pay_high=250_000)

    assert await found(planted, reader, sort="pay") == [high, noted, low, least, unsaid]


async def test_a_filter_leaves_out_a_job_that_does_not_say(planted: Planted) -> None:
    reader = planted.person()
    today = datetime.now(UTC)
    told = added(planted, reader, {}, workplace="hybrid", published=today, location="Boston, MA")
    added(planted, reader, {"office_days": 2}, published=None, location=None)

    assert await found(planted, reader, workplaces=["remote", "hybrid", "on-site"]) == [told]
    assert await found(planted, reader, published_within_days=7) == [told]
    assert await found(planted, reader, place="Boston") == [told]
    assert len(await found(planted, reader)) == 2


async def test_finds_the_jobs_still_being_weighed_rated_or_not(planted: Planted) -> None:
    reader, someone = planted.person(), planted.person()
    best, other, _ = [rated(planted, reader, score) for score in (5, 4, 3)]
    planted.score(someone, other)
    weighed = {"still_weighing": "The move."}
    job = added(planted, reader, weighed, company="Otter Hill")
    added(planted, reader, {"own_fit": 5})
    planted.note(reader, best, **weighed)
    planted.note(someone, other, **weighed)

    assert await found(planted, reader, still_weighing=True) == [best, job]
    assert await found(planted, reader, still_weighing=True, company="otter") == [job]
    assert len(await found(planted, reader, still_weighing=False)) == 5
    assert await found(planted, someone, still_weighing=True) == [other]


async def test_a_note_on_another_boards_posting_of_the_job_finds_it_too(planted: Planted) -> None:
    reader = planted.person()
    listed = planted.posting(title="Keeper of Lamps")
    planted.score(reader, listed)
    copy = planted.posting(title="Keeper of Lamps", source="lever")
    planted.note(reader, copy, still_weighing="The move.")

    assert await found(planted, reader, still_weighing=True) == [listed]


async def test_the_answer_says_whether_they_weigh_any_job_whatever_is_asked_for(
    planted: Planted,
) -> None:
    reader, someone, writer = planted.person(), planted.person(), planted.person()
    listed = rated(planted, reader, 3)
    planted.score(writer, listed)
    planted.note(reader, listed, still_weighing="The move.")
    planted.note(writer, listed, note="Ask about the tide.")

    async def weighing(who: Reader, **asked: Any) -> bool:
        async with client_for(planted.database_url) as client:
            answer = await client.post("/leads/search", json=asked, headers=who.headers)
        said: bool = answer.json()["weighing"]
        return said

    assert await weighing(reader) is True
    assert await weighing(reader, company="No such company") is True
    assert [await weighing(who) for who in (someone, writer)] == [False, False]
