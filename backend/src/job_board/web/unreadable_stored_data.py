"""What the log is told when something kept no longer fits the model that reads it back.

What was kept under older rules, or by newer code since taken back, may be refused by the
rules of today. The request then ends as a server error, and the log takes the error with
its text, in which pydantic quotes what it refused: a sentence the person wrote, say.

Invariant: what is raised in that error's place names the model, each place in
it and the kind of refusal there, and quotes nothing. That holds on every route.
"""

from typing import NoReturn

from fastapi import FastAPI, Request
from pydantic import ValidationError


class Unreadable(Exception):
    """What was kept is refused by the pydantic class that reads it back."""


async def raise_without_its_words(request: Request, refusal: Exception) -> NoReturn:
    assert isinstance(refusal, ValidationError)  # registered for this class only
    problems = refusal.errors(include_url=False, include_context=False, include_input=False)
    refused = ", ".join(
        f"{'.'.join(str(step) for step in problem['loc'])} ({problem['type']})"
        for problem in problems
    )
    # From None, since a traceback prints the error that another was raised from.
    raise Unreadable(f"{refusal.title}: {refused}").with_traceback(refusal.__traceback__) from None


def keep_stored_text_unlogged(app: FastAPI) -> None:
    app.add_exception_handler(ValidationError, raise_without_its_words)
