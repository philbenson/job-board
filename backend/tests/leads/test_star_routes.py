"""The routes that star one of a person's leads and take the star away."""

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from planted_leads import LATER, Planted, Reader, client_for
from sqlalchemy import text
from waiting_sessions import another_connection, until_waiting

from job_board.web.recognized_refusals import NO_SUCH_LEAD

REFUSED_BODY = b'{"detail":"sign-in required"}'


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def star(client: httpx.AsyncClient, reader: Reader, posting: int) -> httpx.Response:
    return await client.put(f"/stars/{posting}", headers=reader.headers)


async def unstar(client: httpx.AsyncClient, reader: Reader, posting: int) -> httpx.Response:
    return await client.delete(f"/stars/{posting}", headers=reader.headers)


def starred(planted: Planted, reader: Reader) -> set[int]:
    """The postings the person has a star on, as the table holds them."""
    with planted.engine.connect() as connection:
        rows = connection.execute(
            text("SELECT posting_id FROM lead_stars WHERE person_id = :id"), {"id": reader.id}
        )
        return set(rows.scalars())


async def leads(client: httpx.AsyncClient, reader: Reader) -> list[tuple[int, bool]]:
    """Each lead of the person's and whether it is starred, in the order listed."""
    response = await client.post("/leads/search", json={}, headers=reader.headers)
    assert response.status_code == 200
    return [(lead["posting_id"], lead["starred"]) for lead in response.json()["leads"]]


def said(answer: httpx.Response) -> tuple[int, bytes]:
    return answer.status_code, answer.content


async def test_a_lead_is_starred_and_unstarred_and_asking_again_changes_nothing(
    planted: Planted,
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        assert [said(await star(client, reader, posting)) for _ in range(2)] == [(204, b"")] * 2
        assert starred(planted, reader) == {posting}
        assert [said(await unstar(client, reader, posting)) for _ in range(2)] == [(204, b"")] * 2

    assert starred(planted, reader) == set()


async def test_a_lead_whose_posting_closed_while_it_was_on_the_page_can_be_starred(
    planted: Planted,
) -> None:
    reader = planted.person()
    posting = planted.posting(closed=True)
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        assert (await star(client, reader, posting)).status_code == 204

    assert starred(planted, reader) == {posting}


async def test_a_lead_read_through_its_twins_rating_can_be_starred(planted: Planted) -> None:
    reader = planted.person()
    planted.score(reader, planted.posting(closed=True))
    shown = planted.posting(board="example-two", source="lever")

    async with client_for(planted.database_url) as client:
        assert (await star(client, reader, shown)).status_code == 204

    assert starred(planted, reader) == {shown}


async def test_only_what_was_rated_for_the_person_can_be_starred(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    unrated, unreadable, others = (planted.posting(title=title) for title in ("A", "B", "C"))
    planted.score(reader, unreadable, score=None, reason=None, outcome="unreadable")
    planted.score(other, others)

    async with client_for(planted.database_url) as client:
        answers = [
            await star(client, reader, posting)
            for posting in (unrated, unreadable, others, 2**63 - 1)
        ]

    assert {said(answer) for answer in answers} == {(404, b'{"detail":"no such lead"}')}
    assert starred(planted, reader) == set()


async def test_unstarring_a_job_takes_its_star_from_every_board(planted: Planted) -> None:
    reader = planted.person()
    one = planted.posting()
    two = planted.posting(board="example-two", source="lever")
    three = planted.posting(board="example-three", source="ashby")
    another = planted.posting(title="Harbour Engineer")
    for posting in (one, two, another):
        planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        for posting in (one, two, another):
            await star(client, reader, posting)
        # The posting given has no star of its own, and need not have one.
        assert (await unstar(client, reader, three)).status_code == 204

    assert starred(planted, reader) == {another}


async def test_a_starred_job_is_starred_whichever_boards_posting_is_shown(
    planted: Planted,
) -> None:
    reader = planted.person()
    rated = planted.posting()
    twin = planted.posting(board="example-two", source="lever")
    other = planted.posting(title="Harbour Engineer")
    planted.score(reader, rated, score=1)
    planted.score(reader, other, score=5)

    async with client_for(planted.database_url) as client:
        assert await leads(client, reader) == [(other, False), (rated, False)]
        await star(client, reader, rated)
        assert await leads(client, reader) == [(rated, True), (other, False)]

        planted.change(rated, closed_at=LATER)
        assert await leads(client, reader) == [(twin, True), (other, False)]

        await unstar(client, reader, twin)
        assert await leads(client, reader) == [(other, False), (twin, False)]


@pytest.mark.parametrize("body", [{"kind": "applied"}, {"kind": "passed"}])
async def test_a_mark_leaves_the_star_and_keeps_the_lead_without_it(
    planted: Planted, body: dict[str, Any]
) -> None:
    reader = planted.person()
    starred_one, other = planted.posting(), planted.posting(title="Harbour Engineer")
    planted.score(reader, starred_one, score=1)
    planted.score(reader, other, score=5)

    async with client_for(planted.database_url) as client:
        await star(client, reader, starred_one)
        made = await client.put(f"/marks/{starred_one}", json=body, headers=reader.headers)
        assert made.status_code == 200
        assert await leads(client, reader) == [(other, False)]

        kept = await client.get("/marks", params=body, headers=reader.headers)
        assert [one["lead"]["posting_id"] for one in kept.json()["marks"]] == [starred_one]
        assert "starred" not in kept.json()["marks"][0]["lead"]
        with planted.engine.connect() as connection:
            stored = connection.execute(
                text("SELECT lead FROM lead_marks WHERE posting_id = :id"), {"id": starred_one}
            ).scalar_one()
        assert "starred" not in stored

        undone = await client.delete(f"/marks/{starred_one}", headers=reader.headers)
        assert undone.status_code == 204
        assert await leads(client, reader) == [(starred_one, True), (other, False)]


async def test_unstarring_what_has_no_star_answers_the_same(planted: Planted) -> None:
    reader = planted.person()
    unrated = planted.posting()

    async with client_for(planted.database_url) as client:
        answers = [await unstar(client, reader, posting) for posting in (unrated, 2**63 - 1)]

    assert {said(answer) for answer in answers} == {(204, b"")}


async def test_nobody_unstars_anothers_lead(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    planted.score(other, posting)

    async with client_for(planted.database_url) as client:
        await star(client, reader, posting)
        assert starred(planted, other) == set()
        assert (await unstar(client, other, posting)).status_code == 204

    assert starred(planted, reader) == {posting}


async def test_one_jobs_stars_given_at_once_on_two_boards_all_succeed(planted: Planted) -> None:
    reader = planted.person()
    one = planted.posting()
    two = planted.posting(board="example-two", source="lever")
    planted.score(reader, one)
    planted.score(reader, two)

    async with client_for(planted.database_url) as client:
        answers = await asyncio.gather(
            *(star(client, reader, posting) for posting in (one, two) * 4)
        )
        assert {answer.status_code for answer in answers} == {204}
        assert starred(planted, reader) == {one, two}

        # Both ways at once: every request is answered, whichever came last.
        answers = await asyncio.gather(
            *(ask(client, reader, posting) for posting in (one, two) * 2 for ask in (star, unstar))
        )
        assert {answer.status_code for answer in answers} == {204}

        assert (await unstar(client, reader, one)).status_code == 204
    assert starred(planted, reader) == set()


# The same known limit as of a mark, in job_board.postings.duplicates.
@pytest.mark.parametrize("edited", ["the starred posting", "its copy"])
async def test_a_copy_loses_the_star_once_one_board_alone_rewords_the_job(
    planted: Planted, edited: str
) -> None:
    reader = planted.person()
    given = planted.posting()
    copy = planted.posting(board="example-two", source="lever")
    planted.score(reader, given, score=5)
    planted.score(reader, copy, score=1)

    async with client_for(planted.database_url) as client:
        await star(client, reader, given)
        assert await leads(client, reader) == [(given, True)]

        planted.change(given if edited == "the starred posting" else copy, title="Principal")
        assert await leads(client, reader) == [(given, True), (copy, False)]


@pytest.mark.parametrize("posting", [0, -1, 2**63, "one"])
async def test_a_posting_number_no_posting_could_have_is_refused(
    planted: Planted, posting: int | str
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        put = await client.put(f"/stars/{posting}", headers=reader.headers)
        deleted = await client.delete(f"/stars/{posting}", headers=reader.headers)

    assert (put.status_code, deleted.status_code) == (422, 422)


async def test_both_routes_ask_for_a_sign_in(planted: Planted) -> None:
    posting = planted.posting()

    async with client_for(planted.database_url) as client:
        answers = [
            await client.put(f"/stars/{posting}"),
            await client.delete(f"/stars/{posting}"),
        ]

    assert {said(answer) for answer in answers} == {(401, REFUSED_BODY)}


async def test_a_star_on_a_job_that_its_person_is_removing_finds_none(planted: Planted) -> None:
    reader = planted.person()
    posting = planted.posting(owner=reader)
    async with client_for(planted.database_url) as client:
        with another_connection(planted.database_url) as removing:
            for held in (
                "SELECT 1 FROM people WHERE id = :person FOR NO KEY UPDATE",
                "DELETE FROM postings WHERE person_id = :person",
            ):
                removing.execute(text(held), {"person": reader.id})
            starring = asyncio.create_task(star(client, reader, posting))
            await until_waiting(planted.database_url, removing)
            removing.commit()
            answer = await starring
    assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_LEAD})
