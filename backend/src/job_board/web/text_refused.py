"""The answer to a text that breaks one of its rules, for the routes that take a long one to declare.

``job_board.web.invalid_requests`` gives the answer, here as to every request it refuses. Declared by
a route, this takes the place of the 422 that FastAPI describes by itself.
"""

from pydantic import BaseModel


class Problem(BaseModel):
    type: str
    loc: list[str | int]
    msg: str


class TextRefused(BaseModel):
    """The app's validation answer: each problem's kind, place and message, quoting nothing."""

    detail: list[Problem]
