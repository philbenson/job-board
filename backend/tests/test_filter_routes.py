"""The filter routes: the person's list, what a change to it would do, and what was dropped.

Each test starts from empty tables in this module's own database, since a
preview reads every open posting.
"""

import asyncio
import secrets
import threading
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from profile_requests import REFUSED_BODY, client_for
from session_tokens import claims, signed
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from job_board.title_filters import routes
from job_board.title_filters.preview import compared
from job_board.title_filters.ruled_out_words import MAX_FILTER_WORDS

START = datetime(2026, 9, 1, 12, tzinfo=UTC)
NOTHING = {"postings": [], "total": 0}


@dataclass(frozen=True)
class Reader:
    """A person already in the table, and the session token that names them."""

    id: int
    headers: dict[str, str]


class Service:
    """The app over this module's database, and the rows a test plants in it."""

    def __init__(self, engine: AsyncEngine, client: httpx.AsyncClient) -> None:
        self.engine = engine
        self.client = client

    async def run(self, sql: str, **values: Any) -> Sequence[Row[Any]]:
        async with self.engine.begin() as connection:
            result = await connection.execute(text(sql), values)
            return result.all() if result.returns_rows else []

    async def person(self, *own_words: str, profile: str | None = None) -> Reader:
        clerk_user_id = f"user_{secrets.token_hex(12)}"
        rows = await self.run(
            "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id", user=clerk_user_id
        )
        person = Reader(
            rows[0][0], {"Authorization": f"Bearer {signed(claims(sub=clerk_user_id))}"}
        )
        if own_words:
            await self.run(
                "INSERT INTO filter_words (person_id, words) VALUES (:person, :words)",
                person=person.id,
                words=list(own_words),
            )
        if profile is not None:
            await self.run(
                "INSERT INTO profiles (person_id, document) "
                "VALUES (:person, CAST(:document AS jsonb))",
                person=person.id,
                document=profile,
            )
        return person

    async def posting(
        self,
        title: str,
        *,
        day: int = 0,
        company: str | None = "Example Co",
        url: str = "https://boards.example.com/jobs/1",
        closed: bool = False,
        source: str = "greenhouse",
        unseen_for: int = 0,
        board: str = "example-board",
        named: bool = True,
    ) -> int:
        """A posting published this many days after the start, last seen this many days ago.

        ``named`` says whether the settings name its board.
        """
        rows = await self.run(
            "WITH named AS (INSERT INTO settings_boards (source, board) "
            "SELECT :source, :board WHERE :named ON CONFLICT DO NOTHING) "
            "INSERT INTO postings (source, board, external_id, title, company_name, url, "
            "first_published_at, source_updated_at, first_seen_at, last_seen_at, closed_at) "
            "VALUES (:source, :board, :external, :title, :company, :url, "
            ":published, now(), :seen, now() - make_interval(days => :unseen), "
            "CASE WHEN :closed THEN now() END) RETURNING id",
            source=source,
            board=board,
            named=named,
            unseen=unseen_for,
            external=str(secrets.randbelow(10**12)),
            title=title,
            company=company,
            url=url,
            published=START + timedelta(days=day),
            seen=START,
            closed=closed,
        )
        posting_id: int = rows[0][0]
        return posting_id

    async def score(self, person: Reader, posting_id: int) -> None:
        await self.run(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
            "VALUES (:person, :posting, 'scored', 3, 'A fair match.', 'a-model')",
            person=person.id,
            posting=posting_id,
        )

    async def drop(
        self,
        person: Reader,
        posting_id: int,
        *,
        kind: str = "word",
        word: str = "sales",
        day: int = 0,
    ) -> None:
        await self.run(
            "INSERT INTO dropped_postings (person_id, posting_id, kind, word, dropped_at) "
            "VALUES (:person, :posting, :kind, :word, :at)",
            person=person.id,
            posting=posting_id,
            kind=kind,
            word=word,
            at=START + timedelta(days=day),
        )

    async def ask(
        self, method: str, path: str, person: Reader, body: object = None, status: int = 200
    ) -> Any:
        response = await self.client.request(method, path, headers=person.headers, json=body)
        assert response.status_code == status, response.text
        return response.json()

    async def preview(self, person: Reader, *entries: str) -> Any:
        return await self.ask("POST", "/filters/words/preview", person, {"words": list(entries)})


@pytest.fixture
async def service(module_database_url: str) -> AsyncIterator[Service]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    async with client_for(module_database_url) as client:
        yield Service(engine, client)
    await engine.dispose()


def ids(answer: Any) -> list[int]:
    return [posting["posting_id"] for posting in answer["postings"]]


async def test_a_list_nobody_saved_reads_as_empty(service: Service) -> None:
    assert await service.ask("GET", "/filters/words", await service.person()) == {"words": []}


async def test_a_saved_list_replaces_the_one_before_and_reads_back(service: Service) -> None:
    person = await service.person("sales")

    saved = await service.ask(
        "PUT", "/filters/words", person, {"words": [" Account executive ", "Manager", "manager"]}
    )

    assert saved == {"words": ["Account executive", "Manager"]}
    assert await service.ask("GET", "/filters/words", person) == saved


async def test_saving_one_persons_list_leaves_anothers(service: Service) -> None:
    person, other = await service.person("sales"), await service.person("manager")

    await service.ask("PUT", "/filters/words", person, {"words": []})

    assert await service.ask("GET", "/filters/words", person) == {"words": []}
    assert await service.ask("GET", "/filters/words", other) == {"words": ["manager"]}


@pytest.mark.parametrize(
    ("method", "path"), [("PUT", "/filters/words"), ("POST", "/filters/words/preview")]
)
@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"words": [" "]}, "A word cannot be blank"),
        ({"words": ["--"]}, "A word must have a letter or a number in it"),
        ({"words": ["x" * 101]}, "A word can be at most 100 characters"),
        (
            {"words": [f"word{number}" for number in range(MAX_FILTER_WORDS + 1)]},
            f"You can list at most {MAX_FILTER_WORDS} words",
        ),
        ({"words": ["sales"], "kind": "word"}, None),
        ({}, None),
    ],
)
async def test_a_list_outside_the_rules_is_refused_and_changes_nothing(
    service: Service, method: str, path: str, body: object, message: str | None
) -> None:
    person = await service.person("manager")

    refused = await service.ask(method, path, person, body, status=422)

    if message is not None:
        assert [entry["msg"] for entry in refused["detail"]] == [message]
    assert await service.ask("GET", "/filters/words", person) == {"words": ["manager"]}


async def test_a_preview_names_what_would_drop_and_what_would_come_back(service: Service) -> None:
    person = await service.person("sales", "manager")
    sales = await service.posting(
        "Sales Engineer", company=None, url="https://boards.example.com/jobs/7"
    )
    await service.posting("Product Manager")
    support = await service.posting(
        "Support Engineer", url="https://boards.example.com/jobs/8", source="jobicy"
    )
    await service.posting("Staff Engineer")

    assert await service.preview(person, "manager", "support") == {
        "drops": {
            "postings": [
                {
                    "posting_id": support,
                    "title": "Support Engineer",
                    "company": "Example Co",
                    "url": "https://boards.example.com/jobs/8",
                    "source": "jobicy",
                    "kind": "word",
                    "word": "support",
                }
            ],
            "total": 1,
        },
        "lets_back": {
            "postings": [
                {
                    "posting_id": sales,
                    "title": "Sales Engineer",
                    "company": "example-board",
                    "url": "https://boards.example.com/jobs/7",
                    "source": "greenhouse",
                    "kind": "word",
                    "word": "sales",
                }
            ],
            "total": 1,
        },
    }


async def test_a_preview_saves_nothing(service: Service) -> None:
    person = await service.person("sales")
    await service.posting("Support Engineer")

    await service.preview(person, "support")

    assert await service.ask("GET", "/filters/words", person) == {"words": ["sales"]}
    assert await service.ask("GET", "/filters/dropped", person) == NOTHING


async def test_a_posting_another_rule_drops_is_not_put_down_to_the_list(service: Service) -> None:
    person = await service.person(
        "sales", profile='{"skills": {"skills": [{"name": "Python", "years": 5}]}}'
    )
    await service.posting("Sales Engineering Intern")
    await service.posting("Ruby Support Engineer")

    # Taking sales off lets nothing back, and support would drop nothing new:
    # the level drops one and the language the other, whatever the list says.
    assert await service.preview(person, "support") == {"drops": NOTHING, "lets_back": NOTHING}


async def test_a_preview_keeps_a_title_the_person_is_looking_for(service: Service) -> None:
    person = await service.person(profile='{"target_titles": ["Product Engineer"]}')
    await service.posting("Senior Product Engineer")
    backend = await service.posting("Product Backend Engineer")

    preview = await service.preview(person, "product")

    assert ids(preview["drops"]) == [backend]


async def test_a_preview_reads_only_open_postings_the_person_has_no_score_for(
    service: Service,
) -> None:
    person, other = await service.person(), await service.person()
    rated = await service.posting("Sales Engineer")
    await service.score(person, rated)
    await service.posting("Sales Lead", closed=True)
    elsewhere = await service.posting("Head of Sales")
    await service.score(other, elsewhere)

    assert ids((await service.preview(person, "sales"))["drops"]) == [elsewhere]


async def test_a_preview_reads_only_postings_the_person_searches_for(service: Service) -> None:
    # A posting outside the search is put to no check, so no word keeps it out or lets it back.
    person = await service.person("night", profile='{"target_titles": ["Operations Coordinator"]}')
    sales = await service.posting("Sales Operations Associate")
    night = await service.posting("Night Operations Associate")
    await service.posting("Sales Engineer")
    await service.posting("Night Nurse")

    preview = await service.preview(person, "sales")

    assert (ids(preview["drops"]), preview["drops"]["total"]) == ([sales], 1)
    assert (ids(preview["lets_back"]), preview["lets_back"]["total"]) == ([night], 1)


async def test_a_preview_leaves_out_what_the_person_pasted_and_its_copies(service: Service) -> None:
    # A pasted posting is put to no check, so no word drops it or lets it back.
    person = await service.person("support")
    for title in ("Sales Engineer", "Support Engineer"):
        await service.posting(title, source="ashby")
        pasted = await service.posting(title, source="greenhouse")
        await service.run(
            "INSERT INTO pasted_links (person_id, source, board, external_id) "
            "SELECT :person, source, board, external_id FROM postings WHERE id = :posting",
            person=person.id,
            posting=pasted,
        )
    sales = await service.posting("Sales Engineer II")

    preview = await service.preview(person, "sales")

    assert (ids(preview["drops"]), preview["drops"]["total"]) == ([sales], 1)
    assert (ids(preview["lets_back"]), preview["lets_back"]["total"]) == ([], 0)


async def test_a_preview_answers_the_newest_fifty_and_counts_the_rest(service: Service) -> None:
    person = await service.person("support")
    sales = [await service.posting(f"Sales Engineer {day}", day=day) for day in range(51)]
    support = [await service.posting(f"Support Engineer {day}", day=day) for day in range(51)]

    preview = await service.preview(person, "sales")

    assert ids(preview["drops"]) == sales[:0:-1]
    assert ids(preview["lets_back"]) == support[:0:-1]
    assert preview["drops"]["total"] == 51
    assert preview["lets_back"]["total"] == 51


async def test_a_preview_counts_a_job_on_several_boards_once(service: Service) -> None:
    person = await service.person("support")
    await service.posting("Sales Engineer", source="lever", day=1)
    sales = await service.posting("Sales Engineer", source="greenhouse")
    await service.posting("Support Engineer", source="ashby", unseen_for=3)
    support = await service.posting("Support Engineer", source="greenhouse")

    preview = await service.preview(person, "sales")

    assert (ids(preview["drops"]), preview["drops"]["total"]) == ([sales], 1)
    assert (ids(preview["lets_back"]), preview["lets_back"]["total"]) == ([support], 1)


async def test_the_service_answers_others_while_a_preview_judges_titles(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await service.person()
    judging, answered = threading.Event(), threading.Event()
    real = compared

    def held(*given: Any) -> Any:
        judging.set()
        assert answered.wait(timeout=30), "no other request was answered meanwhile"
        return real(*given)

    monkeypatch.setattr(routes, "compared", held)
    preview = asyncio.create_task(service.preview(person, "sales"))
    assert await asyncio.to_thread(judging.wait, 30)
    try:
        health = await service.client.get("/health")
    finally:
        answered.set()

    assert health.status_code == 200
    assert await preview == {"drops": NOTHING, "lets_back": NOTHING}


async def test_a_fourth_preview_at_once_is_refused_as_busy_and_the_rest_are_answered(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    people = [await service.person() for _ in range(4)]
    judging, let_go = threading.Event(), threading.Event()
    real = compared

    def held(*given: Any) -> Any:
        judging.set()
        assert let_go.wait(10)
        return real(*given)

    monkeypatch.setattr(routes, "compared", held)
    previews = [
        asyncio.create_task(
            service.client.post(
                "/filters/words/preview", headers=person.headers, json={"words": ["sales"]}
            )
        )
        for person in people
    ]
    try:
        async with asyncio.timeout(5):
            [refused], _ = await asyncio.wait(previews, return_when=asyncio.FIRST_COMPLETED)
        refusal = await refused
        assert refusal.status_code == 503
        assert "try again in a moment" in refusal.json()["detail"]
        assert judging.is_set()
        # Saving is not judging, so it needs no turn.
        await service.ask("PUT", "/filters/words", people[0], {"words": ["sales"]})
    finally:
        let_go.set()

    answered = await asyncio.gather(*previews)
    assert sorted(answer.status_code for answer in answered) == [200, 200, 200, 503]


async def test_dropped_postings_read_newest_first_with_the_reason(service: Service) -> None:
    person = await service.person()
    older = await service.posting("Junior Engineer", day=9)
    ruby = await service.posting("Ruby Engineer", day=1, company=None, source="jobicy")
    sales = await service.posting("Sales Engineer", day=2)
    await service.drop(person, older, kind="level", word="junior", day=1)
    await service.drop(person, ruby, kind="language", word="Ruby", day=2)
    await service.drop(person, sales, day=2)

    dropped = await service.ask("GET", "/filters/dropped", person)

    # Those of one run in the order it read them, newest published first.
    assert ids(dropped) == [sales, ruby, older]
    assert dropped["total"] == 3
    assert dropped["postings"][1] == {
        "posting_id": ruby,
        "title": "Ruby Engineer",
        "company": "example-board",
        "url": "https://boards.example.com/jobs/1",
        "source": "jobicy",
        "kind": "language",
        "word": "Ruby",
    }


async def test_dropped_postings_are_the_persons_own_and_open(service: Service) -> None:
    person, other = await service.person(), await service.person()
    theirs = await service.posting("Sales Engineer")
    await service.drop(other, theirs)
    closed = await service.posting("Sales Lead", closed=True)
    await service.drop(person, closed)

    assert await service.ask("GET", "/filters/dropped", person) == NOTHING
    assert ids(await service.ask("GET", "/filters/dropped", other)) == [theirs]


async def test_a_dropped_posting_leaves_the_list_when_its_board_is_only_someone_elses_link(
    service: Service,
) -> None:
    person = await service.person()
    # Dropped by a run from before the board stopped being theirs.
    linked = await service.posting("Sales Engineer", source="ashby", board="linked", named=False)
    real = await service.posting("Sales Engineer", source="lever")
    for posting in (linked, real):
        await service.drop(person, posting)

    dropped = await service.ask("GET", "/filters/dropped", person)

    assert (ids(dropped), dropped["total"]) == ([real], 1)


async def test_a_job_dropped_on_several_boards_is_listed_and_counted_once(
    service: Service,
) -> None:
    person = await service.person()
    for source in ("lever", "greenhouse"):
        await service.drop(person, await service.posting("Sales Engineer", source=source), day=1)
    # Two openings on the first board are two jobs, as they are among the leads.
    openings = [await service.posting("Sales Engineer", source="ashby", day=day) for day in (1, 0)]
    for opening in openings:
        await service.drop(person, opening)
    await service.drop(person, await service.posting("Sales Lead", source="ashby", unseen_for=3))
    live = await service.posting("Sales Lead", source="lever")
    await service.drop(person, live)

    dropped = await service.ask("GET", "/filters/dropped", person)

    assert sorted(ids(dropped)) == sorted([*openings, live])
    assert dropped["total"] == 3


async def test_dropped_postings_stop_at_a_hundred_and_count_the_rest(service: Service) -> None:
    person = await service.person()
    postings = [await service.posting(f"Sales Engineer {day}", day=day) for day in range(101)]
    for posting_id in postings:
        await service.drop(person, posting_id)

    dropped = await service.ask("GET", "/filters/dropped", person)

    assert ids(dropped) == postings[:0:-1]
    assert dropped["total"] == 101


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/filters/words"),
        ("PUT", "/filters/words"),
        ("POST", "/filters/words/preview"),
        ("GET", "/filters/dropped"),
    ],
)
async def test_every_route_refuses_a_request_without_a_session_token(
    closed_port: int, method: str, path: str
) -> None:
    # A database nobody answers for: the refusal comes before it is asked.
    unreachable = f"postgresql://job_board:s3cret@127.0.0.1:{closed_port}/job_board"
    async with client_for(unreachable) as client:
        response = await client.request(method, path, json={"words": []})

    assert response.status_code == 401
    assert response.content == REFUSED_BODY
