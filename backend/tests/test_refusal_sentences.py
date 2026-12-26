"""A refusal worded as a sentence ends as one: the web app shows many of them as they came.

Read here are the texts that a module which refuses a request names at its top level, and
those it writes into an ``HTTPException`` itself. A text put together inside a function is
not seen. Nor is a rule that the body of a request broke, which has no full stop on purpose:
the web app may name after it what broke the rule.
"""

import ast
from collections.abc import Iterator
from dataclasses import astuple
from importlib import import_module
from pathlib import Path

import pytest

import job_board
from job_board.late_writes import DATA_DELETED
from job_board.on_request.refusals import Refusals
from job_board.told_apart import CHECKING_BUSY, READING_BUSY

SOURCE = Path(job_board.__file__).parent
REFUSING = sorted(
    path
    for path in SOURCE.rglob("*.py")
    if any(name in path.read_text() for name in ("HTTPException", "JSONResponse"))
    and path.name != "validation_answers.py"  # the rules a body broke
)
WAIT_NAMED_AFTER_IT = " the next in"
# The web app compares the first two and shows words of its own. The third is only in the
# description of the API.
NEVER_SHOWN = {READING_BUSY, CHECKING_BUSY, DATA_DELETED}


def _texts_in(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, tuple):
        yield from (part for part in value if isinstance(part, str))
    elif isinstance(value, Refusals):
        yield from astuple(value)
    elif isinstance(value, dict):
        for part in value.values():
            if isinstance(part, str | tuple):
                yield from _texts_in(part)


def _texts_of(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text())
    name = ".".join(path.relative_to(SOURCE.parent).with_suffix("").parts)
    module = import_module(name.removesuffix(".__init__"))
    for statement in tree.body:
        targets = (
            statement.targets
            if isinstance(statement, ast.Assign)
            else [statement.target]
            if isinstance(statement, ast.AnnAssign)
            else []
        )
        for target in targets:
            if isinstance(target, ast.Name):
                yield from _texts_in(getattr(module, target.id))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "HTTPException":
            for given in [*node.args, *(keyword.value for keyword in node.keywords)]:
                if isinstance(given, ast.Constant):
                    yield from _texts_in(given.value)


def _is_a_sentence(text: str) -> bool:
    """Not a short code of the API, such as ``no such lead``, which begins in lower case."""
    return text[:1].isupper() and " " in text


@pytest.mark.parametrize("path", REFUSING, ids=lambda path: str(path.relative_to(SOURCE)))
def test_a_refusal_worded_as_a_sentence_ends_with_a_full_stop(path: Path) -> None:
    unended = [
        text
        for text in _texts_of(path)
        if _is_a_sentence(text)
        and text not in NEVER_SHOWN
        and not text.endswith((".", WAIT_NAMED_AFTER_IT))
    ]
    assert unended == []
