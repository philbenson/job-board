import json
from string import Formatter
from typing import Annotated, Any
from uuid import UUID

import httpx
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator
from pydantic_core._pydantic_core import list_all_errors
from settings_for_tests import make_settings

from job_board.app import create_app
from job_board.web.invalid_requests import WITHOUT_THE_INPUT, answer_refused_requests

SECRET = "sk-ant-api03-secret-value-that-must-not-come-back"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    secret: str


class Friendly(BaseModel):
    word: str
    number: UUID | None = None

    @field_validator("word")
    @classmethod
    def refuse_every_word(cls, word: str) -> str:
        raise ValueError("ce mot est refusé ✗")


def small_app() -> FastAPI:
    app = FastAPI()
    answer_refused_requests(app)

    @app.post("/strict")
    async def strict(body: Strict) -> dict[str, str]:
        return {"name": body.name}

    @app.post("/friendly")
    async def friendly(body: Friendly) -> dict[str, str]:
        return {"word": body.word}

    return app


async def post(path: str, *, content: bytes) -> httpx.Response:
    transport = httpx.ASGITransport(app=small_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post(
            path, content=content, headers={"Content-Type": "application/json"}
        )


async def test_a_missing_field_quotes_nothing_of_the_body() -> None:
    body = json.dumps({"secret": SECRET}).encode()
    response = await post("/strict", content=body)

    assert response.status_code == 422
    (problem,) = response.json()["detail"]
    assert set(problem) == {"type", "loc", "msg"}
    assert problem["loc"] == ["body", "name"]
    assert SECRET not in response.text


async def test_an_extra_key_named_half_a_surrogate_pair_is_still_refused_as_422() -> None:
    # Pydantic cannot read a key that is not text and refuses the whole body, so
    # FastAPI's own answer, which quotes that body, could not be written at all.
    body = b'{"name":"x","secret":"y","\\ud800":1}'
    response = await post("/strict", content=body)

    assert response.status_code == 422
    (problem,) = response.json()["detail"]
    assert set(problem) == {"type", "loc", "msg"}
    assert problem["loc"] == ["body"]


async def test_a_field_nobody_knows_is_refused_without_its_name() -> None:
    # A client that swaps a name and a value would get the value back.
    body = json.dumps({"name": "x", "secret": "y", SECRET: 1}).encode()
    response = await post("/strict", content=body)

    assert response.status_code == 422
    (problem,) = response.json()["detail"]
    assert (problem["type"], problem["loc"]) == ("extra_forbidden", ["body"])
    assert SECRET not in response.text


def bodies() -> dict[str, Any]:
    """What each route of the service that takes a JSON body reads it as."""
    return {
        f"{min(route.methods or ())} {route.path}": Annotated[
            info.annotation, Field(discriminator=info.discriminator)
        ]
        for part in create_app(make_settings()).routes
        if isinstance(router := getattr(part, "original_router", None), APIRouter)
        for route in router.routes
        if isinstance(route, APIRoute) and route.body_field is not None
        for info in (route.body_field.field_info,)
    }


BODIES = bodies()


def filled(schema: dict[str, Any], named: dict[str, Any]) -> Any:
    """A body shaped as ``schema`` asks, with ``SECRET`` for each value."""
    if "$ref" in schema:
        return filled(named[schema["$ref"].rpartition("/")[2]], named)
    if "properties" in schema:
        return {name: filled(value, named) for name, value in schema["properties"].items()}
    if "items" in schema:
        return [filled(schema["items"], named)]
    for either in ("oneOf", "anyOf"):
        if either in schema:
            return filled(schema[either][0], named)
    return SECRET


def test_every_route_with_a_body_is_among_those_read_here() -> None:
    paths = create_app(make_settings()).openapi()["paths"]
    described = {
        f"{method.upper()} {path}"
        for path, methods in paths.items()
        for method, route in methods.items()
        if "application/json" in route.get("requestBody", {}).get("content", {})
    }
    assert BODIES.keys() == described


@pytest.mark.parametrize("route", BODIES)
async def test_no_route_quotes_a_body_it_refuses(route: str) -> None:
    app = FastAPI()
    answer_refused_requests(app)

    async def read(body: Any) -> None:
        pass

    read.__annotations__["body"] = BODIES[route]
    app.post("/")(read)
    schema = TypeAdapter(BODIES[route]).json_schema()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        refused = await client.post("/", json={SECRET: SECRET})
        assert refused.status_code == 422
        for body in (SECRET, [SECRET], {SECRET: SECRET}, filled(schema, schema.get("$defs", {}))):
            answer = await client.post("/", json=body)
            assert SECRET not in answer.text


async def test_a_value_that_is_no_uuid_is_refused_without_its_letter() -> None:
    response = await post("/friendly", content=b'{"word":"x","number":"9f~"}')

    assert "Input should be a valid UUID" in [entry["msg"] for entry in response.json()["detail"]]
    assert "~" not in response.text


# What the library puts in a message from the rule alone, or as a count.
OF_THE_RULE = {
    *("gt", "ge", "lt", "le", "multiple_of", "pattern", "expected", "discriminator"),
    *("min_length", "max_length", "actual_length", "expected_plural", "field_type"),
    *("max_digits", "decimal_places", "whole_digits", "tz_expected", "tz_actual"),
    *("class", "class_name", "method_name", "encoding"),
    *("expected_tags", "expected_schemes", "expected_version"),
}
# These end with a reason. It is a fixed sentence of the library, or of this service.
WITH_A_FIXED_REASON = {
    *("value_error", "assertion_error", "json_invalid", "url_parsing", "url_syntax_violation"),
    *("date_parsing", "date_from_datetime_parsing", "time_parsing", "time_delta_parsing"),
    *("datetime_parsing", "datetime_from_date_parsing"),
}
# A JSON body has no object that could give one of these.
NEVER_OF_JSON = {
    *("no_such_attribute", "get_attribute_error", "iteration_error", "mapping_type"),
    "datetime_object_invalid",
}


def test_every_kind_of_message_that_quotes_the_input_is_said_another_way() -> None:
    # An upgrade of the library may add one.
    takes_more = {
        kind["type"]
        for kind in list_all_errors()
        for _, hole, _, _ in Formatter().parse(kind["message_template_python"])
        if hole and hole not in OF_THE_RULE
    }
    assert takes_more == WITHOUT_THE_INPUT.keys() | WITH_A_FIXED_REASON | NEVER_OF_JSON


async def test_the_answer_is_json_and_carries_any_message_intact() -> None:
    response = await post("/friendly", content=b'{"word":"bonjour"}')

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/json"
    assert response.content.isascii()
    (problem,) = response.json()["detail"]
    assert problem["msg"] == "Value error, ce mot est refusé ✗"
