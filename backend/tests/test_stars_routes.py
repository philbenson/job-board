"""The routes that star one of a person's leads and take the star away."""

import asyncio
from collections.abc import Iterator

import httpx
import pytest
from planted_leads import Planted, Reader, client_for
from sqlalchemy import text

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
