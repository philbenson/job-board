import asyncio
import logging
import secrets
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from session_tokens import claims, signed
from settings_for_tests import make_settings
from sqlalchemy import create_engine, text

from job_board.app import create_app
from job_board.links.saving import MOST_IN_A_DAY, MOST_LIVE_LINKS

# In the past, so a link pasted by a request now is later than every reading planted at it.
EARLIER = datetime.now(UTC) - timedelta(hours=2)


@asynccontextmanager
async def client_for(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings(database_url=database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@dataclass(frozen=True)
class Reader:
    """A person already in the table, and the session token that names them."""

    id: int
    headers: dict[str, str]


class Planted:
    """The rows one test adds, on boards named for that test alone, all removed after it."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = create_engine(database_url)
        self.board = f"example-{secrets.token_hex(6)}"
        self.people: list[int] = []

    def run(self, sql: str, **values: Any) -> list[Any]:
        with self.engine.begin() as connection:
            result = connection.execute(text(sql), values)
            return list(result.scalars()) if result.returns_rows else []

    def person(self) -> Reader:
        user = f"user_{secrets.token_hex(12)}"
        [person_id] = self.run(
            "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id", user=user
        )
        self.people.append(person_id)
        return Reader(person_id, {"Authorization": f"Bearer {signed(claims(sub=user))}"})

    def address(self, number: int = 1001) -> str:
        return f"https://job-boards.greenhouse.io/{self.board}/jobs/{number}"

    def link(
        self,
        reader: Reader,
        number: int = 1001,
        *,
        pasted: datetime = EARLIER,
        removed: datetime | None = None,
    ) -> int:
        [link_id] = self.run(
            "INSERT INTO pasted_links (person_id, source, board, external_id, pasted_at, "
            "removed_at) VALUES (:person, 'greenhouse', :board, :external, :pasted, :removed) "
            "RETURNING id",
            person=reader.id,
            board=self.board,
            external=str(number),
            pasted=pasted,
            removed=removed,
        )
        found: int = link_id
        return found

    def posting(
        self,
        number: int = 1001,
        *,
        closed: bool = False,
        source: str = "greenhouse",
        listed_for: timedelta = timedelta(0),
        ago: timedelta = timedelta(0),
    ) -> int:
        """A posting listed for this long until this long ago, when it closed if it did."""
        [posting_id] = self.run(
            "INSERT INTO postings (source, board, external_id, title, company_name, location, url, "
            "source_updated_at, first_seen_at, last_seen_at, closed_at) VALUES (:source, "
            ":board, :external, 'Harbour Engineer', 'Example Co', 'Remote', :url, now(), "
            ":first, :last, CASE WHEN :closed THEN CAST(:last AS timestamptz) END) RETURNING id",
            source=source,
            first=datetime.now(UTC) - ago - listed_for,
            last=datetime.now(UTC) - ago,
            board=self.board,
            external=str(number),
            url=f"https://boards.example.com/jobs/{number}",
            closed=closed,
        )
        found: int = posting_id
        return found

    def attempt(
        self, started: datetime, outcome: str = "succeeded", *, source: str = "greenhouse"
    ) -> None:
        self.run(
            "INSERT INTO fetch_runs (source, board, started_at, finished_at, outcome, failure) "
            "VALUES (:source, :board, :started, :started, :outcome, "
            "CASE WHEN :outcome = 'failed' THEN 'status' END)",
            source=source,
            board=self.board,
            started=started,
            outcome=outcome,
        )

    def score(
        self,
        reader: Reader,
        posting_id: int,
        outcome: str = "scored",
        *,
        score: int = 4,
        fit: int | None = None,
    ) -> None:
        rated = outcome == "scored"
        self.run(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, fit, model) "
            "VALUES (:person, :posting, :outcome, :score, :reason, :fit, 'a-model')",
            person=reader.id,
            posting=posting_id,
            outcome=outcome,
            score=score if rated else None,
            reason=f"Reason for a {score}." if rated else None,
            fit=fit,
        )

    def remove(self) -> None:
        self.run("DELETE FROM people WHERE id = ANY(:ids)", ids=self.people)
        self.run("DELETE FROM postings WHERE board = :board", board=self.board)
        self.run("DELETE FROM fetch_runs WHERE board = :board", board=self.board)
        self.engine.dispose()


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


def scored(link: dict[str, Any]) -> tuple[str, int | None, str | None, int | None]:
    """What a link says of its job's rating: how it stands, the score, the reason and the fit."""
    posting = link["posting"]
    return posting["scoring"], posting["score"], posting["reason"], posting["fit"]


NOT_SCORED = ("not_yet", None, None, None)


async def add(client: httpx.AsyncClient, reader: Reader, address: str) -> httpx.Response:
    return await client.post("/links", headers=reader.headers, json={"address": address})


async def links_of(client: httpx.AsyncClient, reader: Reader) -> list[dict[str, Any]]:
    response = await client.get("/links", headers=reader.headers)
    assert response.status_code == 200
    links: list[dict[str, Any]] = response.json()["links"]
    return links


async def only_link(planted: Planted, reader: Reader) -> dict[str, Any]:
    async with client_for(planted.database_url) as client:
        [link] = await links_of(client, reader)
    return link


async def test_every_route_needs_a_signed_in_person(planted: Planted) -> None:
    async with client_for(planted.database_url) as client:
        answers = [
            await client.get("/links"),
            await client.post("/links", json={"address": planted.address()}),
            await client.delete("/links/1"),
        ]

    assert [answer.status_code for answer in answers] == [401, 401, 401]


async def test_keeps_what_the_address_names_and_answers_the_link(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        response = await add(client, reader, planted.address() + "?gh_src=secret#apply")
        listed = await links_of(client, reader)

    assert response.status_code == 201
    link = response.json()
    assert listed == [link]
    assert {name: link[name] for name in link if name not in ("id", "pasted_at")} == {
        "source": "greenhouse",
        "board": planted.board,
        "external_id": "1001",
        "state": "waiting",
        "posting": None,
    }
    # Nothing else of the address is kept, anywhere in the row.
    [row] = planted.run(
        "SELECT to_jsonb(p)::text FROM pasted_links p WHERE id = :id", id=link["id"]
    )
    assert "secret" not in row and "http" not in row


@pytest.mark.parametrize(
    ("address", "reason", "says"),
    [
        ("https://jobs.example.com/1", "not-a-job-address", "Greenhouse, Lever or Ashby"),
        ("https://jobs.example.com/1", "not-a-job-address", "cannot read yet"),
        # A real job's address, but for its scheme.
        ("http://jobs.lever.co/larkspur/1", "not-a-job-address", "starts with https://"),
        ("jobs.lever.co/larkspur/1", "not-a-job-address", "starts with https://"),
        ("https://jobs.example.com/?gh_jid=1001", "employer-page", "which Greenhouse board"),
        ("https://jobs.eu.lever.co/larkspur/1", "european-lever", "not read yet"),
        ("https://" + "a" * 3000, "too-long", "too long"),
    ],
)
async def test_refuses_an_address_with_a_sentence_and_never_repeats_it(
    planted: Planted, address: str, reason: str, says: str
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        response = await add(client, reader, address)
        listed = await links_of(client, reader)

    assert response.status_code == 422
    assert response.json()["reason"] == reason
    assert says in response.json()["detail"]
    assert address not in response.text
    assert listed == []


async def test_a_pasted_address_is_kept_out_of_the_logs(
    planted: Planted, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reader = planted.person()
    for number in range(1, MOST_LIVE_LINKS):
        planted.link(reader, number, pasted=EARLIER - timedelta(days=3))

    async with client_for(planted.database_url) as client:
        # The service sets a level on its own loggers as it starts, which would hide their finest.
        caplog.set_level(logging.DEBUG, logger="job_board")
        answers = [
            await add(client, reader, planted.address(501) + "?gh_src=a-private-code"),
            await add(client, reader, "https://jobs.example.com/a-private-code"),
            await add(client, reader, planted.address(502) + "?gh_src=a-private-code"),
        ]

    assert [answer.status_code for answer in answers] == [201, 422, 409]
    assert "a-private-code" not in caplog.text


async def test_refuses_a_body_with_anything_but_an_address(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        response = await client.post(
            "/links", headers=reader.headers, json={"address": planted.address(), "state": "open"}
        )

    assert response.status_code == 422


async def test_adding_the_same_posting_again_answers_with_the_link_there_is(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        first = await add(client, reader, planted.address())
        # The same posting under another of its source's addresses.
        again = await add(
            client, reader, f"https://boards.greenhouse.io/{planted.board.upper()}/jobs/1001/"
        )
        listed = await links_of(client, reader)

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert listed == [first.json()]


async def test_lists_newest_first_and_leaves_out_removed_links(planted: Planted) -> None:
    reader = planted.person()
    older = planted.link(reader, 1, pasted=EARLIER)
    newer = planted.link(reader, 2, pasted=EARLIER + timedelta(minutes=1))
    planted.link(reader, 3, removed=EARLIER + timedelta(minutes=2))

    async with client_for(planted.database_url) as client:
        listed = await links_of(client, reader)

    assert [link["id"] for link in listed] == [newer, older]


async def test_removing_a_link_takes_it_off_the_list_and_keeps_its_row(planted: Planted) -> None:
    reader = planted.person()
    link_id = planted.link(reader)
    async with client_for(planted.database_url) as client:
        removed = await client.delete(f"/links/{link_id}", headers=reader.headers)
        again = await client.delete(f"/links/{link_id}", headers=reader.headers)
        listed = await links_of(client, reader)
        readded = await add(client, reader, planted.address())

    assert (removed.status_code, again.status_code) == (204, 404)
    assert listed == []
    [kept] = planted.run("SELECT removed_at FROM pasted_links WHERE id = :id", id=link_id)
    assert kept is not None
    assert readded.status_code == 201
    assert readded.json()["id"] != link_id


async def test_an_id_past_the_tables_range_is_refused_not_an_error(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        response = await client.delete(f"/links/{2**63}", headers=reader.headers)

    assert response.status_code == 422


async def test_two_people_with_the_same_link_each_have_their_own(planted: Planted) -> None:
    first, second = planted.person(), planted.person()
    posting = planted.posting()
    planted.score(first, posting)
    theirs = planted.link(first)
    async with client_for(planted.database_url) as client:
        added = await add(client, second, planted.address())
        not_theirs = await client.delete(f"/links/{theirs}", headers=second.headers)
        unknown = await client.delete(f"/links/{2**62}", headers=second.headers)
        first_sees, second_sees = await links_of(client, first), await links_of(client, second)

    # New to the second person, whoever else has pasted it.
    assert added.status_code == 201
    assert (not_theirs.status_code, not_theirs.json()) == (unknown.status_code, unknown.json())
    assert not_theirs.status_code == 404
    assert [link["id"] for link in first_sees] == [theirs]
    assert [link["id"] for link in second_sees] == [added.json()["id"]]
    assert scored(first_sees[0]) == ("scored", 4, "Reason for a 4.", None)
    assert scored(second_sees[0]) == NOT_SCORED


async def test_refuses_a_link_past_the_most_live_ones(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    long_ago = EARLIER - timedelta(days=3)
    ids = [planted.link(reader, number, pasted=long_ago) for number in range(1, MOST_LIVE_LINKS)]
    async with client_for(planted.database_url) as client:
        last = await add(client, reader, planted.address(501))
        refused = await add(client, reader, planted.address(502))
        there = await add(client, reader, planted.address(1))
        others = await add(client, other, planted.address(502))
        await client.delete(f"/links/{ids[0]}", headers=reader.headers)
        after_removing = await add(client, reader, planted.address(502))

    assert last.status_code == 201
    assert refused.status_code == 409
    assert refused.json()["reason"] == "too-many-links"
    assert str(MOST_LIVE_LINKS) in refused.json()["detail"]
    assert "keeps its score, but leaves your leads" in refused.json()["detail"]
    assert there.status_code == 200  # the one there is, not another
    assert others.status_code == 201
    assert after_removing.status_code == 201


async def test_refuses_a_link_past_the_most_in_a_day_removed_ones_included(
    planted: Planted,
) -> None:
    reader = planted.person()
    oldest = datetime.now(UTC) - timedelta(hours=20, minutes=30)
    for number in range(MOST_IN_A_DAY - 1):
        planted.link(reader, number, pasted=oldest + timedelta(seconds=number), removed=EARLIER)
    planted.link(reader, 400, pasted=EARLIER - timedelta(days=1), removed=EARLIER)
    async with client_for(planted.database_url) as client:
        last = await add(client, reader, planted.address(501))
        refused = await add(client, reader, planted.address(502))

    assert last.status_code == 201
    assert refused.status_code == 429
    assert refused.json()["reason"] == "too-many-today"
    assert str(MOST_IN_A_DAY) in refused.json()["detail"]
    assert refused.json()["detail"].endswith("You can add the next in 3 hours and 30 minutes.")


async def test_links_added_at_once_never_pass_the_cap_or_repeat_one(planted: Planted) -> None:
    reader = planted.person()
    for number in range(1, MOST_LIVE_LINKS):
        planted.link(reader, number, pasted=EARLIER - timedelta(days=3))
    async with client_for(planted.database_url) as client:
        answers = await asyncio.gather(
            *(add(client, reader, planted.address(500 + number % 2)) for number in range(6))
        )
        listed = await links_of(client, reader)

    assert sorted(answer.status_code for answer in answers) == [200, 200, 201, 409, 409, 409]
    assert len(listed) == MOST_LIVE_LINKS


async def test_is_open_with_its_posting_when_the_board_lists_it(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.posting()
    planted.attempt(EARLIER + timedelta(hours=1))
    # Whatever happened to a later attempt, the posting is there.
    planted.attempt(EARLIER + timedelta(minutes=90), "failed")

    link = await only_link(planted, reader)

    assert link["state"] == "open"
    assert link["posting"] == {
        "title": "Harbour Engineer",
        "company": "Example Co",
        "location": "Remote",
        "url": "https://boards.example.com/jobs/1001",
        "scoring": "not_yet",
        "score": None,
        "reason": None,
        "fit": None,
        "marked": None,
    }


async def test_says_the_persons_score_its_reason_and_the_fit(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.score(reader, planted.posting(), score=2, fit=35)

    assert scored(await only_link(planted, reader)) == ("scored", 2, "Reason for a 2.", 35)


async def test_says_when_the_answer_about_the_posting_could_not_be_read(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.score(reader, planted.posting(), "unreadable")

    assert scored(await only_link(planted, reader)) == ("unreadable", None, None, None)


@pytest.mark.parametrize("own", [None, "unreadable"])
@pytest.mark.parametrize("closed", [False, True])
async def test_reads_the_rating_of_a_copy_on_another_board(
    planted: Planted, closed: bool, own: str | None
) -> None:
    reader = planted.person()
    planted.link(reader)
    posting = planted.posting()
    if own is not None:
        planted.score(reader, posting, own)
    planted.score(reader, planted.posting(7, source="lever", closed=closed), score=5, fit=90)

    assert scored(await only_link(planted, reader)) == ("scored", 5, "Reason for a 5.", 90)


@pytest.mark.parametrize("stored", [("lever", "ashby"), ("ashby", "lever")])
async def test_reads_its_own_rating_before_a_copys_and_the_first_boards_of_two_copies(
    planted: Planted, stored: tuple[str, str]
) -> None:
    # A lead reads them in the same order, so the two never show different scores.
    reader = planted.person()
    planted.link(reader)
    posting = planted.posting()
    for source in stored:  # whichever was stored first, Ashby's comes before Lever's
        copy = planted.posting(7, source=source)
        planted.score(reader, copy, score=3 if source == "ashby" else 5)
    of_a_copy = scored(await only_link(planted, reader))

    planted.score(reader, posting, score=1)

    assert of_a_copy == ("scored", 3, "Reason for a 3.", None)
    assert scored(await only_link(planted, reader)) == ("scored", 1, "Reason for a 1.", None)


async def test_waits_for_its_own_rating_when_a_copys_could_not_be_read(planted: Planted) -> None:
    # Such an answer stops only the posting it was about.
    reader = planted.person()
    planted.link(reader)
    planted.posting()
    planted.score(reader, planted.posting(7, source="lever"), "unreadable")

    assert scored(await only_link(planted, reader)) == NOT_SCORED


@pytest.mark.parametrize("kind", ["applied", "passed"])
async def test_says_when_they_marked_the_job_on_this_board_or_another(
    planted: Planted, kind: str
) -> None:
    reader, other = planted.person(), planted.person()
    for number in (1001, 7):
        planted.link(reader, number)
        planted.link(other, number)
    planted.posting()
    copy = planted.posting(7, source="lever")
    planted.run(
        "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
        "VALUES (:person, :posting, :kind, '{}')",
        person=reader.id,
        posting=copy,
        kind=kind,
    )

    async with client_for(planted.database_url) as client:
        [_, theirs] = await links_of(client, reader)
        [_, anothers] = await links_of(client, other)

    assert (theirs["posting"]["marked"], theirs["posting"]["scoring"]) == (kind, "not_yet")
    assert anothers["posting"]["marked"] is None


async def test_says_the_mark_on_the_very_posting_before_an_older_one_on_its_job(
    planted: Planted,
) -> None:
    reader = planted.person()
    planted.link(reader, 1001)
    planted.link(reader, 7)
    for number, kind in ((1001, "passed"), (7, "applied")):
        planted.run(
            "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
            "VALUES (:person, :posting, :kind, '{}')",
            person=reader.id,
            posting=planted.posting(number),
            kind=kind,
        )

    async with client_for(planted.database_url) as client:
        links = await links_of(client, reader)

    assert {link["external_id"]: link["posting"]["marked"] for link in links} == {
        "1001": "passed",
        "7": "applied",
    }


async def test_a_score_that_is_not_for_this_job_is_not_the_link_s(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    planted.link(reader)
    planted.posting()
    planted.score(reader, planted.posting(7))  # another opening on the same board
    # The same words on another board, gone long before this one was listed.
    month, week = timedelta(days=30), timedelta(days=7)
    earlier = planted.posting(8, source="lever", closed=True, listed_for=week, ago=month)
    planted.score(reader, earlier)
    planted.score(other, planted.posting(9, source="ashby"))

    assert scored(await only_link(planted, reader)) == NOT_SCORED


async def test_a_closed_job_is_not_scored_by_a_copy_listed_long_after_it(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.posting(closed=True, listed_for=timedelta(days=7), ago=timedelta(days=30))
    planted.attempt(EARLIER + timedelta(hours=1))
    planted.score(reader, planted.posting(7, source="lever"))

    assert scored(await only_link(planted, reader)) == NOT_SCORED


async def test_is_closed_once_a_reading_since_no_longer_lists_it(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.posting(closed=True)
    planted.attempt(EARLIER + timedelta(hours=1))

    link = await only_link(planted, reader)

    assert link["state"] == "closed"
    assert link["posting"]["title"] == "Harbour Engineer"


async def test_waits_though_a_closed_posting_is_known_from_before_it_was_pasted(
    planted: Planted,
) -> None:
    # A board read only for links is closed when its last link goes, so a
    # posting closed before the paste may well be open on its board.
    reader = planted.person()
    planted.link(reader)
    planted.posting(closed=True)
    planted.attempt(EARLIER - timedelta(hours=1))

    link = await only_link(planted, reader)

    assert (link["state"], link["posting"]) == ("waiting", None)


async def test_is_not_listed_once_a_reading_since_never_had_it(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.posting(2002)
    planted.attempt(EARLIER + timedelta(hours=1))
    planted.attempt(EARLIER + timedelta(minutes=90), "failed")  # takes back nothing

    link = await only_link(planted, reader)

    assert (link["state"], link["posting"]) == ("not_listed", None)


async def test_a_reading_that_finds_an_empty_board_is_a_reading(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.attempt(EARLIER + timedelta(hours=1), "empty")

    assert (await only_link(planted, reader))["state"] == "not_listed"


async def test_is_not_reached_while_every_attempt_since_has_failed(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.attempt(EARLIER - timedelta(hours=1))
    planted.attempt(EARLIER + timedelta(hours=1), "failed")

    assert (await only_link(planted, reader))["state"] == "not_reached"


async def test_waits_while_only_attempts_before_it_was_pasted_are_known(planted: Planted) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.attempt(EARLIER - timedelta(minutes=1), "failed")

    assert (await only_link(planted, reader))["state"] == "waiting"


@pytest.mark.parametrize("outcome", ["succeeded", "failed"])
async def test_waits_while_only_another_sources_board_of_that_name_is_tried(
    planted: Planted, outcome: str
) -> None:
    reader = planted.person()
    planted.link(reader)
    planted.attempt(EARLIER + timedelta(hours=1), outcome, source="lever")

    assert (await only_link(planted, reader))["state"] == "waiting"


async def test_links_go_with_the_person(planted: Planted) -> None:
    reader = planted.person()
    link_id = planted.link(reader)
    planted.run("DELETE FROM people WHERE id = :id", id=reader.id)

    assert planted.run("SELECT id FROM pasted_links WHERE id = :id", id=link_id) == []
