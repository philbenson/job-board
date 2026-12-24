"""The answer to a write whose person's data was deleted while it was on its way.

Such a request passed the sign-in while the person's row was there, sent from
another tab as the row went, say. Everything kept of a person hangs on that row
by a foreign key, so the database refuses the write, and nothing of it is kept.
That is a deletion that worked and no fault of the service: the request is
answered 409, for every route here, and never as a server error.

Invariant: only a foreign key to ``people`` is answered so. Any other refusal of
the database's is a fault, and stays the server error it was.
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from psycopg.errors import ForeignKeyViolation
from sqlalchemy.exc import IntegrityError

from job_board.models import Base, Person

NOT_SAVED = "Your data was deleted while this was on its way, so nothing was saved"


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


async def answer_late_write(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, IntegrityError)  # registered for this class only
    if not person_is_gone(error):
        raise error
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": NOT_SAVED})


def answer_late_writes(app: FastAPI) -> None:
    app.add_exception_handler(IntegrityError, answer_late_write)
