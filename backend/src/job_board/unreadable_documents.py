"""What the log is told when something kept no longer fits the model that reads it back.

A profile, a brief or an answer kept under older rules, or by newer code since
taken back, may be one that the rules of today refuse. The request then ends as
a server error, and the log takes the error with its text, in which the
validation library quotes what it refused: a sentence the person wrote, say.

Invariant: what is raised in that error's place names the model, each place in
it and the kind of refusal there, and quotes nothing. It is put there for every
route at once, so a new thing that is kept needs nothing added here.
"""

from typing import NoReturn

from fastapi import FastAPI, Request
from pydantic import ValidationError


class Unreadable(Exception):
    """Something kept was refused by the model that reads it back."""


async def raise_without_its_words(request: Request, refusal: Exception) -> NoReturn:
    assert isinstance(refusal, ValidationError)  # registered for this class only
    problems = refusal.errors(include_url=False, include_context=False, include_input=False)
    refused = ", ".join(
        f"{'.'.join(str(step) for step in problem['loc'])} ({problem['type']})"
        for problem in problems
    )
    # From None, since a traceback prints the error that another was raised from.
    raise Unreadable(f"{refusal.title}: {refused}").with_traceback(refusal.__traceback__) from None


def log_unreadable_documents_without_their_words(app: FastAPI) -> None:
    app.add_exception_handler(ValidationError, raise_without_its_words)
