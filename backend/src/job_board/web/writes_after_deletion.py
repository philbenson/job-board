"""The answer to a write whose person's data was deleted while it was on its way.

Such a request passed the sign-in while the person's row was there, sent from
another tab as the row went, say. Everything kept of a person hangs on that row
by a foreign key, so the database refuses the write, and nothing of it is kept.
That is a deletion that worked and no fault of the service: the request is
answered 409, whichever route it was for, and never as a server error.

Invariant: only a foreign key to ``people`` is answered so. Any other refusal of
the database's is a fault, and stays the server error it was.

Invariant: the API's description says it of every route that can answer so. One
that answers 409 for reasons of its own names this one beside them, by
``DATA_DELETED``; to every other it is added here.
"""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from psycopg.errors import ForeignKeyViolation
from sqlalchemy.exc import IntegrityError

from job_board.models import Base, Person
from job_board.web.signed_in_person import Refused

NOT_SAVED = "Your data was deleted while this was on its way, so nothing was saved."
DATA_DELETED = "The person's data was deleted while this was on its way"  # for the description

# Sent as a PUT or a POST for a signed-in person, and never answered so: two only
# read, and one looks for the update it corrects first, and finds none.
SAVE_NOTHING_NEW = {
    "/filters/words/preview",
    "/leads/search",
    "/marks/{posting_id}/updates/{update_id}",
}


def person_is_gone(error: IntegrityError) -> bool:
    """Whether the write was refused because its person is no longer there.

    Read from what the constraint refers to, so a new table of a person's data
    is covered with nothing added here.
    """
    if not isinstance(error.orig, ForeignKeyViolation):
        return False
    refusal = error.orig.diag
    table = Base.metadata.tables.get(refusal.table_name or "")
    return table is not None and any(
        key.name == refusal.constraint_name and key.referred_table is Person.__table__
        for key in table.foreign_key_constraints
    )


async def answer_write_after_deletion(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, IntegrityError)  # registered for this class only
    if not person_is_gone(error):
        raise error
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": NOT_SAVED})


def answer_writes_after_deletion(app: FastAPI) -> None:
    """Answers such a write on every route of the app, and has its description say so."""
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
