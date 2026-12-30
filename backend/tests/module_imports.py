"""What the modules of ``job_board`` import and name, read from their source without running it.

An import counts wherever it stands: inside a function and under ``TYPE_CHECKING`` too.
One made from a text, with ``importlib``, is not seen: ``test_provider_seam.py`` refuses that.
"""

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import job_board

SOURCE = Path(job_board.__file__).parent


@cache
def modules() -> dict[str, ast.Module]:
    """Each module by its name inside the package: ``marks.routes``, and ``marks`` for a folder."""
    return {
        ".".join(path.relative_to(SOURCE).with_suffix("").parts).removesuffix(".__init__"): (
            ast.parse(path.read_text(encoding="utf-8"))
        )
        for path in sorted(SOURCE.rglob("*.py"))
    }


def part_of(name: str) -> str:
    """The package or module directly under ``job_board`` that a module is, or is in."""
    return name.partition(".")[0]


def imports_of(tree: ast.AST) -> Iterator[str]:
    """The full name of all that is imported, wherever in the module it stands."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            # A relative name says nothing without its file's place, so it would go unjudged.
            assert node.module and not node.level, f"Write the whole name: {ast.unparse(node)}"
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def names_of(tree: ast.AST) -> Iterator[str]:
    """Every name imported from a module, and every name and attribute read."""
    for node in ast.walk(tree):
        match node:
            case ast.ImportFrom():
                yield from (alias.name for alias in node.names)
            case ast.Name():
                yield node.id
            case ast.Attribute():
                yield node.attr
