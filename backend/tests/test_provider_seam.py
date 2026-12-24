"""Only ``job_board/providers/`` knows a model provider's client.

Read from the source, so a module that reaches past the seam fails here before
anybody meets a second provider it was not written for.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import job_board

SOURCE = Path(job_board.__file__).parent
SEAM = "providers/"
CLIENTS = frozenset({"anthropic", "langchain_anthropic"})
# LangChain's way to build a model from a provider's name, and Python's to import a module from
# its own: either would reach a client where no import shows it.
BY_NAME = frozenset({"init_chat_model", "importlib", "__import__"})


def _packages(tree: ast.AST) -> Iterator[str]:
    """The package each import reaches into, wherever in the module it stands."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]


def _names(tree: ast.AST) -> Iterator[str]:
    """Every name imported from a module, and every name and attribute read."""
    for node in ast.walk(tree):
        match node:
            case ast.ImportFrom():
                yield from (alias.name for alias in node.names)
            case ast.Name():
                yield node.id
            case ast.Attribute():
                yield node.attr


def reaches_past_the_seam(source: str) -> list[str]:
    tree = ast.parse(source)
    packages = set(_packages(tree))
    return sorted(CLIENTS & packages | BY_NAME & (packages | set(_names(tree))))


def test_the_check_reads_every_way_to_reach_a_client() -> None:
    for source, found in {
        "import anthropic": ["anthropic"],
        "import langchain_anthropic.chat_models as chat": ["langchain_anthropic"],
        "from anthropic.types import Message": ["anthropic"],
        "def late():\n    from langchain_anthropic import ChatAnthropic": ["langchain_anthropic"],
        "from langchain.chat_models import init_chat_model": ["init_chat_model"],
        "from langchain import chat_models\nchat_models.init_chat_model('m')": ["init_chat_model"],
        "from importlib import import_module": ["importlib"],
        "import importlib": ["importlib"],
        "__import__('anthropic')": ["__import__"],
        "from job_board.providers.anthropic import ANTHROPIC": [],
        "from job_board.providers import anthropic": [],
        "from langchain_core.messages import AIMessage  # anthropic": [],
    }.items():
        assert reaches_past_the_seam(source) == found, source


def test_nothing_outside_the_providers_knows_a_providers_client() -> None:
    found = {
        path.relative_to(SOURCE).as_posix(): names
        for path in sorted(SOURCE.rglob("*.py"))
        if not path.relative_to(SOURCE).as_posix().startswith(SEAM)
        and (names := reaches_past_the_seam(path.read_text(encoding="utf-8")))
    }
    assert found == {}, "What a provider's client does goes in job_board/providers/"
