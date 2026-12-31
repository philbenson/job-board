"""Every request that names a posting, tried on a posting that belongs to one person.

To anybody else its number is one that does not exist, though they rated, starred, marked and had
something written about a job with the same words. Its owner can do all of it with no rating.

The requests come from the app's own description, so one that is added later is tried here with
nobody naming it. It fails until this file knows what each number in it is the number of, what to
send for each field that it cannot do without, and how to send a posting's number wherever it takes
one. Each failure says which is owed.

What the description does not show is not tried: a route left out of it, a posting named by words,
or one that is reached from the number of something else.
"""

import json
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

import httpx
import pytest
from marked_leads import KEPT_LEAD
from planted_briefs import RESUME, asked_for, person_ready
from planted_everywhere import every_row
from planted_leads import Planted, Reader
from settings_for_tests import make_settings
from table_rows import run

from job_board.app import create_app
from job_board.briefs.routes import brief_model_factory
from job_board.model_runs.refusals import NO_TEXT_YET
from job_board.model_runs.tasks import ModelRuns
from job_board.models import LARGEST_BIGINT
from job_board.questions.routes import question_model_factory
from job_board.tailoring.routes import tailoring_model_factory
from job_board.web.recognized_refusals import NO_SUCH_LEAD

NO_SUCH_NUMBER = LARGEST_BIGINT

# What the numbers that a request takes are the numbers of. One with a low limit, such as a year
# or a share of a hundred, can be the number of no row and is not looked at.
NAMES_A_POSTING = {"posting_id", "about"}
NUMBERS_SOMETHING_ELSE = {
    "brief",
    "document_id",
    "edits",
    "link_id",
    "losing",
    "offset",
    "resume",
    "update_id",
}


@dataclass(frozen=True)
class Kept:
    """The numbers of what a person keeps about a job, as a page that shows it sends them."""

    brief: int = NO_SUCH_NUMBER
    resume: int = NO_SUCH_NUMBER
    update: int = NO_SUCH_NUMBER
    document: int = NO_SUCH_NUMBER


FILLED: Mapping[str, Callable[[Kept], Any]] = {
    "brief": lambda kept: kept.brief,
    "document_id": lambda kept: kept.document,
    "edits": lambda _: 0,
    "happened_on": lambda _: "2026-10-01",
    "losing": lambda _: 1,
    "note": lambda _: "Ask about the tide.",
    "question": lambda _: "Is this one worth my evening?",
    "resume": lambda kept: kept.resume,
    "text": lambda _: "Mara Quill\nLed a team of eight.",
    "title": lambda _: "Canal Engineer",  # a correction of nothing would change no posting
    "update_id": lambda kept: kept.update,
}


class Answer(NamedTuple):
    """All that an answer says, so that two are the same only if nothing tells them apart."""

    status: int
    body: str
    headers: Mapping[str, str]


type Schema = Mapping[str, Any]

DESCRIPTION: Schema = create_app(make_settings()).openapi()


def _options(schema: Schema) -> list[Schema]:
    """What a schema that is only named, or is one of several, may be; else itself."""
    if "$ref" in schema:
        named = schema["$ref"].rpartition("/")[2]
        return _options(DESCRIPTION["components"]["schemas"][named])
    several = schema.get("oneOf") or schema.get("anyOf") or schema.get("allOf")
    return [option for one in several for option in _options(one)] if several else [schema]


def _numbers_in(name: str, schema: Schema) -> Iterator[str]:
    """The name of each field, however deep, that a whole number of any size may be sent in."""
    for option in _options(schema):
        if option.get("type") == "integer" and option.get("maximum", LARGEST_BIGINT) > 2**31:
            yield name
        if "items" in option:
            yield from _numbers_in(name, option["items"])
        for field, inside in option.get("properties", {}).items():
            yield from _numbers_in(field, inside)


def _numbers_sent(sent: Any) -> Iterator[str]:
    """The name of each field, however deep, that a request sends a number in."""
    if isinstance(sent, dict):
        for field, inside in sent.items():
            if isinstance(inside, int):
                yield field
            yield from _numbers_sent(inside)


class Unfilled(Exception):
    """A field that a request cannot do without, and that nothing here says how to fill."""


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    described: Schema

    def __str__(self) -> str:
        return f"{self.method} {self.path}"

    @property
    def parameters(self) -> dict[str, tuple[str, bool, Schema]]:
        return {
            one["name"]: (one["in"], one.get("required", False), one["schema"])
            for one in self.described.get("parameters", [])
        }

    @property
    def body(self) -> Schema | None:
        """The schema of its body: of JSON, or of whatever else it takes in its place."""
        if "requestBody" not in self.described:
            return None
        content = self.described["requestBody"]["content"]
        kind = "application/json" if "application/json" in content else next(iter(content))
        schema: Schema = content[kind]["schema"]
        return schema

    def numbers(self) -> Iterator[str]:
        """The name of each number that it takes, once for each place it takes one in."""
        for name, (_, _, schema) in self.parameters.items():
            yield from _numbers_in(name, schema)
        yield from _numbers_in("body", self.body or {})

    async def sent(
        self, client: httpx.AsyncClient, reader: Reader, posting: int, kept: Kept
    ) -> Answer:
        """The answer to the person, about the posting of the number."""
        by_place: dict[str, dict[str, Any]] = {"path": {}, "query": {}, "header": {}}
        try:
            for name, (place, required, schema) in self.parameters.items():
                if required or name in {*FILLED, *NAMES_A_POSTING}:
                    by_place[place][name] = self._value(name, schema, posting, kept)
            body = None if self.body is None else self._value("body", self.body, posting, kept)
        except Unfilled as unfilled:
            pytest.fail(
                f"{self} names a posting and cannot do without {unfilled}, which nothing here "
                "fills. Say in FILLED what to send there, so that the request is tried on a "
                "posting that belongs to somebody else."
            )
        takes = [name for name in self.numbers() if name in NAMES_A_POSTING]
        numbers = _numbers_sent({**by_place, "body": body})
        sends = [name for name in numbers if name in NAMES_A_POSTING]
        assert len(sends) == len(takes), (
            f"{self} takes a posting's number, and this file sends {len(sends)} of {len(takes)}. "
            "Have Request._value fill the field, or pick the shape of the body, that it leaves "
            "out, so that the request is tried on a posting that belongs to somebody else."
        )
        answer = await client.request(
            self.method,
            self.path.format(**by_place["path"]),
            params=by_place["query"],
            json=body,
            headers=reader.headers | by_place["header"],
        )
        assert answer.status_code != 422, (
            f"{self} refuses what this file sends, so nothing was tried: {answer.text}. Correct "
            "what FILLED says of the fields named there."
        )
        return Answer(answer.status_code, answer.text, dict(answer.headers))

    def _value(self, name: str, schema: Schema, posting: int, kept: Kept) -> Any:
        if name in NAMES_A_POSTING and name in _numbers_in(name, schema):
            return posting  # a text can have the same name
        if name in FILLED:
            return FILLED[name](kept)
        first = _options(schema)[0]
        if "const" in first:
            return first["const"]
        if "enum" in first:
            return first["enum"][0]
        if {"type": "null"} in _options(schema):
            return None
        if "properties" not in first:
            raise Unfilled(repr(name))
        needed = {*first.get("required", []), *FILLED, *NAMES_A_POSTING}
        return {
            field: self._value(field, inside, posting, kept)
            for field, inside in first["properties"].items()
            if field in needed
        }


REQUESTS = [
    Request(method.upper(), path, described)
    for path, methods in DESCRIPTION["paths"].items()
    for method, described in methods.items()
]
OF_A_POSTING = [one for one in REQUESTS if not NAMES_A_POSTING.isdisjoint(one.numbers())]
# What starts a run that asks a model is the only thing answered before it is done.
ASKS_A_MODEL = [one for one in OF_A_POSTING if "202" in one.described["responses"]]
each_request = pytest.mark.parametrize("request_", OF_A_POSTING, ids=str)
each_that_asks_a_model = pytest.mark.parametrize("request_", ASKS_A_MODEL, ids=str)


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    planted = Planted(migrated_database_url)
    yield planted
    planted.remove()


@pytest.fixture
async def client(planted: Planted) -> AsyncIterator[httpx.AsyncClient]:
    """It closes, and ends each run that a request started, before what is planted goes."""
    app = create_app(make_settings(database_url=planted.database_url))

    def no_model(key: str) -> None:
        raise AssertionError("the answer to a request does not wait for a model")

    for factory in (brief_model_factory, question_model_factory, tailoring_model_factory):
        app.dependency_overrides[factory] = lambda: no_model
    app.state.model_runs = ModelRuns(grace_seconds=0.1)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


def keeps_everything(planted: Planted, reader: Reader, posting: int) -> Kept:
    """The person stars the posting, applies, writes an update and a note, keeps a document, and
    has a brief and a resume written.
    """
    lines = RESUME.splitlines()
    tailored = {
        "source": lines,
        "contact": [1],
        "sections": [],
        "replaced": 0,
        "left_out": 0,
        "headings_replaced": 0,
        "edited": None,
        "edits": 0,
    }
    run(
        planted.database_url,
        "INSERT INTO lead_stars (person_id, posting_id) VALUES (:person, :posting)",
        person=reader.id,
        posting=posting,
    )
    run(
        planted.database_url,
        "INSERT INTO job_notes (person_id, posting_id, note) VALUES (:person, :posting, 'Mine.')",
        person=reader.id,
        posting=posting,
    )
    (document,) = run(
        planted.database_url,
        "INSERT INTO job_documents (person_id, posting_id, kind, title, text) "
        "VALUES (:person, :posting, 'resume', 'Mine', 'Mine.') RETURNING id",
        person=reader.id,
        posting=posting,
    )
    (update,) = run(
        planted.database_url,
        "WITH marked AS (INSERT INTO lead_marks (person_id, posting_id, kind, lead) VALUES "
        "(:person, :posting, 'applied', CAST(:lead AS jsonb)) RETURNING id) "
        "INSERT INTO application_updates (mark_id, happened_on, stage) "
        "SELECT id, '2026-10-01', 'heard-back' FROM marked RETURNING id",
        person=reader.id,
        posting=posting,
        lead=json.dumps(KEPT_LEAD),
    )
    return Kept(
        brief=asked_for(planted, reader, posting, seconds_ago=60),
        resume=asked_for(
            planted, reader, posting, seconds_ago=60, kind="resume", document=tailored
        ),
        update=update.id,
        document=document.id,
    )


@dataclass(frozen=True)
class SameWords:
    """A person's own posting, and a board's with its words that somebody else keeps all on."""

    owner: Reader
    owned: int
    stranger: Reader
    kept: Kept


@pytest.fixture
def same_words(planted: Planted) -> SameWords:
    owner, stranger = person_ready(planted), person_ready(planted)
    owned, listed = planted.posting(owner=owner), planted.posting()
    planted.score(stranger, listed)
    keeps_everything(planted, owner, owned)
    return SameWords(owner, owned, stranger, keeps_everything(planted, stranger, listed))


def test_each_number_that_a_request_takes_is_known() -> None:
    taken = {number: str(request) for request in REQUESTS for number in request.numbers()}
    unknown = {
        number: request
        for number, request in taken.items()
        if number not in NAMES_A_POSTING | NUMBERS_SOMETHING_ELSE
    }
    assert not unknown, (
        f"nothing says what these are the numbers of: {unknown}. Add each to NAMES_A_POSTING if "
        "it is a posting's, which tries its request on a posting that belongs to somebody else, "
        "or to NUMBERS_SOMETHING_ELSE."
    )
    assert taken.keys() == NAMES_A_POSTING | NUMBERS_SOMETHING_ELSE, "one is taken by no request"


@each_request
async def test_to_anybody_else_its_number_is_one_that_does_not_exist(
    client: httpx.AsyncClient, planted: Planted, same_words: SameWords, request_: Request
) -> None:
    stranger, kept = same_words.stranger, same_words.kept
    expected = await request_.sent(client, stranger, NO_SUCH_NUMBER, kept)
    before = every_row(planted.database_url)
    answered = await request_.sent(client, stranger, same_words.owned, kept)
    assert answered == expected
    assert every_row(planted.database_url) == before


@each_request
async def test_nobody_else_learns_from_a_boards_posting_that_somebody_added_its_job(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    owner, stranger = person_ready(planted), person_ready(planted)
    listed = planted.posting()
    planted.posting(owner=owner)
    expected = await request_.sent(client, stranger, NO_SUCH_NUMBER, Kept())
    assert await request_.sent(client, stranger, listed, Kept()) == expected


async def test_nothing_that_anybody_else_sends_keeps_its_owner_from_deleting_their_data(
    client: httpx.AsyncClient, planted: Planted, same_words: SameWords
) -> None:
    # A mark, a star and a document hold the posting that they are on.
    for request in OF_A_POSTING:
        await request.sent(client, same_words.stranger, same_words.owned, same_words.kept)
    gone = await client.delete("/me", headers=same_words.owner.headers)
    assert gone.status_code == 204
    left = run(planted.database_url, "SELECT 1 FROM postings WHERE id = :id", id=same_words.owned)
    assert left == []


@each_request
async def test_its_owner_can_ask_for_all_that_a_rated_job_allows(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    owner = person_ready(planted)
    owned = planted.posting(owner=owner)
    of_no_lead = await request_.sent(client, owner, NO_SUCH_NUMBER, Kept())
    answer = await request_.sent(client, owner, owned, Kept())
    if of_no_lead.status == 404 and json.loads(of_no_lead.body) == {"detail": NO_SUCH_LEAD}:
        assert answer.status in range(200, 300), answer.body
    else:  # it is about something kept on the job, and nothing is kept yet
        assert answer == of_no_lead


@each_request
async def test_its_owner_can_change_and_take_back_what_they_keep_on_it(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    owner = person_ready(planted)
    owned = planted.posting(owner=owner)
    kept = keeps_everything(planted, owner, owned)
    answer = await request_.sent(client, owner, owned, kept)
    assert answer.status in range(200, 300), answer.body


@each_request
async def test_a_boards_posting_stays_as_the_board_gave_it(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    reader, listed = person_ready(planted), planted.posting()
    planted.score(reader, listed)
    kept = keeps_everything(planted, reader, listed)
    before = every_row(planted.database_url)["postings"]
    await request_.sent(client, reader, listed, kept)
    assert every_row(planted.database_url)["postings"] == before


@each_that_asks_a_model
async def test_a_model_is_asked_nothing_about_a_job_whose_text_its_owner_has_not_given(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    owner = person_ready(planted)
    without = planted.posting(owner=owner, content=None)
    before = every_row(planted.database_url)
    answer = await request_.sent(client, owner, without, Kept())
    assert (answer.status, json.loads(answer.body)) == (409, {"detail": NO_TEXT_YET})
    assert every_row(planted.database_url) == before


@each_that_asks_a_model
async def test_a_boards_posting_with_no_text_is_asked_about_all_the_same(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    reader = person_ready(planted)
    posting = planted.posting(content=None)
    planted.score(reader, posting)
    answer = await request_.sent(client, reader, posting, Kept())
    assert answer.status == 202, answer.body


# Made-up requests, to see what the tests above would make of each.
A_NUMBER = {"type": "integer"}
WITH_A_NUMBER = {"properties": {"about": A_NUMBER}}


def _taking(body: Schema) -> Request:
    content = {"application/json": {"schema": body}}
    return Request("POST", "/made-up", {"requestBody": {"content": content}})


async def _sent_to(answer: httpx.Response, request_: Request) -> tuple[Answer, str]:
    """What the made-up request gives for that answer, and all that was sent in it."""
    asked: list[httpx.Request] = []

    def answers(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return answer

    transport = httpx.MockTransport(answers)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        given = await request_.sent(client, Reader(0, {}), 1234, Kept())
    (request,) = asked
    return given, f"{request.url} {request.content.decode()}"


@pytest.mark.parametrize(
    "request_",
    [
        Request(
            "GET",
            "/made-up",
            {"parameters": [{"name": "posting_id", "in": "query", "schema": A_NUMBER}]},
        ),
        _taking(WITH_A_NUMBER),
    ],
    ids=str,
)
async def test_a_number_that_a_request_can_do_without_is_sent(request_: Request) -> None:
    _, sent = await _sent_to(httpx.Response(200), request_)
    assert "1234" in sent


@pytest.mark.parametrize(
    "body",
    [{"properties": {"job": WITH_A_NUMBER}}, {"anyOf": [{"properties": {}}, WITH_A_NUMBER]}],
    ids=["inside a field that it can do without", "in the second of two shapes"],
)
async def test_a_request_that_was_not_sent_the_number_it_takes_fails(body: Schema) -> None:
    with pytest.raises(AssertionError, match=r"POST /made-up .* sends 0 of 1\."):
        await _sent_to(httpx.Response(200), _taking(body))


async def test_answers_that_only_a_header_tells_apart_are_not_the_same() -> None:
    found, none = [
        (await _sent_to(httpx.Response(404, headers={"X-Found": count}), _taking(WITH_A_NUMBER)))[0]
        for count in ("1", "0")
    ]
    assert found != none
