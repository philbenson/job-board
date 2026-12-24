"""Only ``job_board/providers/`` knows a model provider's client, and loads it when it is used.

The first is read from the source, so a module that reaches past the seam, or
takes one provider's own module, fails here before anybody meets a second
provider it was not written for.
"""

import ast
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import job_board

SOURCE = Path(job_board.__file__).parent
SEAM = "providers/"
CLIENTS = frozenset(
    {
        "anthropic",
        "google",
        "langchain_anthropic",
        "langchain_google_genai",
        "langchain_openai",
        "openai",
    }
)
# The other packages a provider's module may import, which every provider shares.
SHARED = frozenset({"httpx2", "langchain_core", "pydantic"})
# What another module may import of the package. A provider's own module would tie it
# to that provider, whichever one the person's key is of.
OPEN = frozenset(
    {
        "job_board.providers.history",
        "job_board.providers.named",
        "job_board.providers.provider",
    }
)
# The evaluation measures one provider's model, on the operator's key and no person's.
ALLOWED = {"evaluation/settings.py": ["job_board.providers.anthropic"]}
# LangChain's way to build a model from a provider's name, and Python's to import a module from
# its own: either would reach a client where no import shows it.
BY_NAME = frozenset({"init_chat_model", "importlib", "__import__"})
# Each prints itself and the clients loaded once it is.
LOADED = """\
import importlib, sys
clients = sys.argv[1].split(",")
for name in sys.argv[2:]:
    importlib.import_module(name)
    print(name, *(client for client in clients if client in sys.modules))
"""


def _imports(tree: ast.AST) -> Iterator[str]:
    """The full name of all that is imported, wherever in the module it stands."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def _packages(tree: ast.AST) -> set[str]:
    return {name.split(".")[0] for name in _imports(tree)}


def _of_the_seam(tree: ast.AST) -> set[str]:
    """The modules of ``job_board.providers`` that are reached, or the package where it is whole."""
    names = (name.split(".")[:3] for name in _imports(tree))
    return {".".join(name) for name in names if name[:2] == ["job_board", "providers"]}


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
    packages = _packages(tree)
    by_name = BY_NAME & (packages | set(_names(tree)))
    return sorted(CLIENTS & packages | by_name | _of_the_seam(tree) - OPEN)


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
        "import openai": ["openai"],
        "from google import genai": ["google"],
        "from langchain_openai import ChatOpenAI": ["langchain_openai"],
        "from job_board.providers.anthropic import ANTHROPIC": ["job_board.providers.anthropic"],
        "from job_board.providers import anthropic": ["job_board.providers.anthropic"],
        "import job_board.providers.anthropic as anthropic": ["job_board.providers.anthropic"],
        "from job_board import providers": ["job_board.providers"],
        "from job_board.providers.named import PROVIDERS": [],
        "from job_board.providers.provider import Provider": [],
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
    assert found == ALLOWED, "What a provider's client does goes in job_board/providers/"


def test_the_check_knows_every_client_the_providers_import() -> None:
    """One missing from ``CLIENTS`` could be imported anywhere, and nothing above would say so."""
    imported = {
        package
        for path in (SOURCE / SEAM).rglob("*.py")
        for package in _packages(ast.parse(path.read_text(encoding="utf-8")))
    }
    assert imported - sys.stdlib_module_names - SHARED - {"job_board"} == CLIENTS


def test_no_providers_client_is_loaded_before_it_is_used() -> None:
    """One process loads them in turn, so the first line with a client names who brought it in."""
    modules = [
        "job_board.providers.named",
        "job_board.providers.openai",
        "job_board.providers.google",
        "job_board.environment_refusal",
        "job_board.functions.dispatch",
        "job_board.app",
    ]
    loaded = subprocess.run(
        [sys.executable, "-c", LOADED, ",".join(sorted(CLIENTS)), *modules],
        capture_output=True,
        text=True,
        check=True,
    )
    assert loaded.stdout.splitlines() == modules
