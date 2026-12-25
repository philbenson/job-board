"""One answer for every request the service cannot read, and it never quotes the request.

When a body or a parameter fails validation, FastAPI's own 422 repeats what was
sent: for a missing field, or a body that is not an object, that is the whole
body, and a body can carry a secret such as a person's model key. This answer
keeps only each problem's type, location and message, and of the location of a
field nobody knows, only where it stood: its name is whatever the sender wrote.
A message that would quote a value is said without it.

The answer is written in ASCII alone, with every other character escaped. JSON
can spell half of a surrogate pair, and no UTF-8 text can hold one. The
validation library refuses one before it reaches a location or a message, but
if one ever did, writing it unescaped would turn a refusal into a server error.
"""

import json
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

KEPT = ("type", "loc", "msg")  # "input" and "ctx" can quote what was sent
# The kinds whose message, as the validation library writes it, quotes what was
# sent, or a character of it. The names in braces are the rule's own values.
WITHOUT_THE_INPUT = {
    "union_tag_invalid": "Input should have one of the expected tags: {expected_tags}",
    "uuid_parsing": "Input should be a valid UUID",
    "bytes_invalid_encoding": "Data should be valid {encoding}",
}


class AsciiJSONResponse(JSONResponse):
    def render(self, content: Any) -> bytes:
        return json.dumps(content, allow_nan=False, separators=(",", ":")).encode("ascii")


def _told(problem: dict[str, Any]) -> dict[str, Any]:
    told = {name: problem[name] for name in KEPT if name in problem}
    if problem["type"] == "extra_forbidden":
        told["loc"] = problem["loc"][:-1]
    if problem["type"] in WITHOUT_THE_INPUT:
        told["msg"] = WITHOUT_THE_INPUT[problem["type"]].format(**problem["ctx"])
    return told


async def answer_quietly(request: Request, refusal: Exception) -> AsciiJSONResponse:
    assert isinstance(refusal, RequestValidationError)  # registered for this class only
    problems = [_told(problem) for problem in refusal.errors()]
    return AsciiJSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": jsonable_encoder(problems)},
    )


def answer_refused_requests(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, answer_quietly)
