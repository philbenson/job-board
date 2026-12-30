"""Every private name that a test reaches by a text, and why it must.

Whoever changes a private name does not look for it in a test, so a test that needs one says why.
Ruff asks that of a line that reads one (``SLF001``), and does not see one that is a text, as in
``monkeypatch.setattr(runs, "_run", …)``. Those are listed here. One that is put together from
pieces is seen by neither.
"""

import ast
import re
from collections.abc import Iterator

from repository_paths import TESTS

WHY = {
    "test_deletion_routes.py: _remove_person": "each try at a deletion begins there, and a"
    " deadlock has to be made ready before each",
    "test_evaluation_command.py: langsmith.client._tracing_control_thread_func": "the client"
    " starts this thread as it is made, and it may ask LangSmith before the refusal or after it",
    "test_functions_scoring.py: _still_locked": "nothing else is given the lock's own session,"
    " whose limits are asked for",
    "test_interview_model.py: _async_client": "LangChain's own name, which the service's Anthropic"
    " model replaces: an upgrade may change it",
    "test_interview_model.py: _client": "as for _async_client",
    "test_interview_runs.py: _run": "a person or a claim has to go after the claim is made and"
    " before the run's steps are pruned, which run_interview does in one call",
    "test_question_runs.py: _reply": "the clock is put forward after each request to the model",
    "test_scoring_daily_limit.py: _record": "nothing a caller passes makes this one insert fail",
}

A_PRIVATE_NAME = re.compile(r"(\w+\.)*_[A-Za-z]\w*(\.\w+)*")


def texts_in(node: ast.AST) -> Iterator[str]:
    """Each whole text, but no piece of an f-string, and no ending that a word is asked for."""
    match node:
        case ast.Constant(value=str(text)):
            yield text
        case ast.JoinedStr() | ast.Call(func=ast.Attribute(attr="endswith")):
            return
    for part in ast.iter_child_nodes(node):
        yield from texts_in(part)


def test_every_private_name_a_test_reaches_by_a_text_has_its_reason() -> None:
    reached = {
        f"{path.name}: {text}"
        for path in TESTS.rglob("*.py")
        for text in texts_in(ast.parse(path.read_text(encoding="utf-8")))
        if A_PRIVATE_NAME.fullmatch(text)
    }

    assert reached == WHY.keys(), "list a new one in WHY with its reason, and take out one gone"
