"""Every request that names a posting, tried on a posting that belongs to one person.

To anybody else its number is one that does not exist, though they rated, starred, marked and had
something written about a job with the same words. Its owner can do all of it with no rating.

The requests come from the app's own description, so one that is added later is tried here with
nobody naming it. It fails until this file knows what each number in it is the number of, and what
to send for each field that it cannot do without. Each failure says which is owed.
"""

import json
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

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
NUMBERS_SOMETHING_ELSE = {"brief", "edits", "link_id", "losing", "offset", "resume", "update_id"}


@dataclass(frozen=True)
class Kept:
    """The numbers of what a person keeps about a job, as a page that shows it sends them."""

    brief: int = NO_SUCH_NUMBER
    resume: int = NO_SUCH_NUMBER
    update: int = NO_SUCH_NUMBER


FILLED: Mapping[str, Callable[[Kept], Any]] = {
    "brief": lambda kept: kept.brief,
    "edits": lambda _: 0,
    "happened_on": lambda _: "2026-10-01",
    "losing": lambda _: 1,
    "question": lambda _: "Is this one worth my evening?",
    "resume": lambda kept: kept.resume,
    "text": lambda _: "Mara Quill\nLed a team of eight.",
    "update_id": lambda kept: kept.update,
}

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
            if one["in"] != "header"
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

    def numbers(self) -> set[str]:
        of_parameters = (
            number
            for name, (_, _, schema) in self.parameters.items()
            for number in _numbers_in(name, schema)
        )
        return {*of_parameters, *_numbers_in("body", self.body or {})}

    async def sent(
        self, client: httpx.AsyncClient, reader: Reader, posting: int, kept: Kept
    ) -> tuple[int, str]:
        """The status and the body of the answer to the person, about the posting of the number."""
        path: dict[str, Any] = {}
        query: dict[str, Any] = {}
        try:
            for name, (place, required, schema) in self.parameters.items():
                if required or name in FILLED:
                    into = path if place == "path" else query
                    into[name] = self._value(name, schema, posting, kept)
            body = None if self.body is None else self._value("body", self.body, posting, kept)
        except Unfilled as unfilled:
            pytest.fail(
                f"{self} names a posting and cannot do without {unfilled}, which nothing here "
                "fills. Say in FILLED what to send there, so that the request is tried on a "
                "posting that belongs to somebody else."
            )
        answer = await client.request(
            self.method,
            self.path.format(**path),
            params=query,
            json=body,
            headers=reader.headers,
        )
        assert answer.status_code != 422, (
            f"{self} refuses what this file sends, so nothing was tried: {answer.text}. Correct "
            "what FILLED says of the fields named there."
        )
        return answer.status_code, answer.text

    def _value(self, name: str, schema: Schema, posting: int, kept: Kept) -> Any:
        if name in NAMES_A_POSTING:
            return posting
        if name in FILLED:
            return FILLED[name](kept)
        first = _options(schema)[0]
        if "const" in first:
            return first["const"]
        if "enum" in first:
            return first["enum"][0]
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
OF_A_POSTING = [one for one in REQUESTS if one.numbers() & NAMES_A_POSTING]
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
    """The person stars the posting, applies, writes an update, and has both documents written."""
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
    # A mark, a star and a document hold the posting that they are on: with one of a stranger's
    # there, the owner's deletion would fail.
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
    status, body = await request_.sent(client, owner, owned, Kept())
    if of_no_lead == (404, json.dumps({"detail": NO_SUCH_LEAD}, separators=(",", ":"))):
        assert status in range(200, 300), body
    else:  # it is about something kept on the job, and nothing is kept yet
        assert (status, body) == of_no_lead


@each_request
async def test_its_owner_can_change_and_take_back_what_they_keep_on_it(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    owner = person_ready(planted)
    owned = planted.posting(owner=owner)
    kept = keeps_everything(planted, owner, owned)
    status, body = await request_.sent(client, owner, owned, kept)
    assert status in range(200, 300), body


@each_that_asks_a_model
async def test_a_model_is_asked_nothing_about_a_job_whose_text_its_owner_has_not_given(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    owner = person_ready(planted)
    without = planted.posting(owner=owner, content=None)
    before = every_row(planted.database_url)
    status, body = await request_.sent(client, owner, without, Kept())
    assert (status, json.loads(body)) == (409, {"detail": NO_TEXT_YET})
    assert every_row(planted.database_url) == before


@each_that_asks_a_model
async def test_a_boards_posting_with_no_text_is_asked_about_all_the_same(
    client: httpx.AsyncClient, planted: Planted, request_: Request
) -> None:
    reader = person_ready(planted)
    posting = planted.posting(content=None)
    planted.score(reader, posting)
    status, body = await request_.sent(client, reader, posting, Kept())
    assert status == 202, body
