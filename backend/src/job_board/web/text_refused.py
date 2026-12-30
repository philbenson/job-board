"""The answer to a text that breaks one of its rules, as the routes that take a long one declare it.

``job_board.web.invalid_requests`` gives the answer, as to every request it refuses. Declared by a
route, this takes the place of the 422 that FastAPI describes by itself.
"""

from pydantic import BaseModel


class Problem(BaseModel):
    type: str
    loc: list[str | int]
    msg: str


class TextRefused(BaseModel):
    """The app's validation answer: each problem's kind, place and message, quoting nothing."""

    detail: list[Problem]
