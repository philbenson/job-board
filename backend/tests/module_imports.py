"""What the modules of ``job_board`` import and name, read from their source without running it.

An import counts wherever it stands, inside a function and under ``TYPE_CHECKING`` too. Three ways
to reach a name are not seen here. ``test_provider_seam.py`` refuses a module imported from a text,
with ``importlib``, but not inside ``providers/``. mypy refuses a name taken from a module that has
it only by an import of its own, and ruff refuses ``import *``.
"""

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import job_board

SOURCE = Path(job_board.__file__).parent


def tree_of(path: Path) -> ast.Module:
    """The file as a tree. A relative import is refused: its name says nothing without the file's
    place, so nobody would judge it.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert not node.level, f"{path}: write the whole name in {ast.unparse(node)!r}"
    return tree


@cache
def modules() -> dict[str, ast.Module]:
    """Each module by its name inside the package: ``marks.routes``, and ``marks`` for a folder."""
    return {
        ".".join(path.relative_to(SOURCE).with_suffix("").parts).removesuffix(".__init__"): (
            tree_of(path)
        )
        for path in sorted(SOURCE.rglob("*.py"))
    }


def part_of(name: str) -> str:
    """The package or module directly under ``job_board`` that a module is, or is in."""
    return name.partition(".")[0]


def imports_of(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def names_of(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        match node:
            case ast.ImportFrom():
                yield from (alias.name for alias in node.names)
            case ast.Name():
                yield node.id
            case ast.Attribute():
                yield node.attr
