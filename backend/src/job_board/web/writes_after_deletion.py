"""The answer to a write whose person's data was deleted while it was on its way.

Such a request was sent from another tab as the row went, say. Everything kept of a
person hangs on that row by a foreign key, so the database refuses the write. That is no
fault of the service, so the answer is 409 and not a server error.

Invariant: only a foreign key to ``people`` is answered so. Any other refusal of
the database's stays the server error it was.

Invariant: the API's description says it of every route that can answer so. A route that
answers 409 for reasons of its own names this one beside them, by ``DATA_DELETED``; to
every other it is added here.
"""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from job_board.person_row import says_person_is_gone
from job_board.web.signed_in_person import Refused

NOT_SAVED = "Your data was deleted while this was on its way, so nothing was saved."
DATA_DELETED = "The person's data was deleted while this was on its way"  # for the description

# Sent as a PUT or a POST for a signed-in person, and never answered so: two only
# read. The others look first for the update or the document they correct, or for the lead they
# star or keep a note on, and find none.
SAVE_NOTHING_NEW = {
    "/filters/words/preview",
    "/leads/search",
    "/leads/{posting_id}/documents/{document_id}",
    "/leads/{posting_id}/note",
    "/marks/{posting_id}/updates/{update_id}",
    "/stars/{posting_id}",
}


async def answer_write_after_deletion(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, IntegrityError)  # registered for this class only
    if not says_person_is_gone(error):
        raise error
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": NOT_SAVED})


def answer_writes_after_deletion(app: FastAPI) -> None:
    app.add_exception_handler(IntegrityError, answer_write_after_deletion)
    describe = app.openapi

    def describe_the_answer() -> dict[str, Any]:
        description = describe()
        for path, routes in description["paths"].items():
            if path in SAVE_NOTHING_NEW:
                continue
            for method in routes.keys() & {"put", "post"}:
                if "security" in routes[method]:
                    routes[method]["responses"].setdefault("409", _declared())
        return description

    app.openapi = describe_the_answer  # type: ignore[method-assign]


def _declared() -> dict[str, Any]:
    refused = {"$ref": f"#/components/schemas/{Refused.__name__}"}
    return {"description": DATA_DELETED, "content": {"application/json": {"schema": refused}}}
