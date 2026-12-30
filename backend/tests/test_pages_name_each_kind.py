"""What names several kinds of writing names every one, and the backend's page names every package.

A kind is looked for as a word in a whole file. So a file that names it once passes, however many
of its other sentences leave it out. *Adding a kind of writing about a job*, in
``docs/changing-the-code.md``, says which sentences to read.
"""

import re
from pathlib import Path

import pytest
from module_imports import SOURCE, modules, names_of, part_of

from job_board.table_codes import WRITING_KINDS

REPOSITORY = Path(__file__).parents[2]
# Each kind's word is its code, but where the pages use that for something else: a resume is also
# what a person uploads. "tailor" is in both "tailored resume" and "tailors your resume".
WORDS: dict[str, str] = {kind: kind.replace("_", " ") for kind in WRITING_KINDS}
WORDS["resume"] = "tailor"


def _plain(text: str) -> str:
    """Its words alone, so that ``cover_letter`` and one wrapped in a comment are "cover letter"."""
    return re.sub(r"[\W_]+", " ", text).lower()


def _texts() -> dict[str, str]:
    """The pages, the web app's components and the backend's modules, by their paths.

    Without the module that lists the kinds, and without the packages that write one kind each,
    which name another only to compare.
    """
    writers = {part_of(name) for name, tree in modules().items() if "Writing" in names_of(tree)}
    paths = [
        *REPOSITORY.glob("README.md"),
        *REPOSITORY.glob("*/README.md"),
        *REPOSITORY.glob("docs/*.md"),
        *(
            path
            for path in REPOSITORY.glob("frontend/src/components/**/*.ts*")
            if ".test." not in path.name
        ),
        *(
            path
            for path in SOURCE.rglob("*.py")
            if path.relative_to(SOURCE).parts[0] not in {"table_codes.py", *writers}
        ),
    ]
    return {str(path.relative_to(REPOSITORY)): path.read_text(encoding="utf-8") for path in paths}


def left_out(text: str, words: dict[str, str]) -> list[str]:
    """The words that a text leaves out, if it names two of the kinds or more."""
    plain = _plain(text)
    unnamed = {kind: word for kind, word in words.items() if word not in plain}
    if len(unnamed) > len(words) - 2:
        return []
    # Beside two other kinds, ``has_resume`` in the code is of the tailored one.
    return [word for kind, word in unnamed.items() if _plain(kind) not in plain]


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ("A brief, a cover letter and a tailored resume", []),
        ("briefs, tailored_resume  # and a cover\n    # letter", []),
        ("a brief or a tailored resume", ["cover letter"]),
        ("a brief of the job", []),
        ("has_brief, has_resume, has_cover_letter", []),
    ],
)
def test_a_text_that_names_two_kinds_leaves_out_the_third(text: str, missing: list[str]) -> None:
    words = {"brief": "brief", "resume": "tailor", "cover_letter": "cover letter"}
    assert left_out(text, words) == missing


def test_what_names_several_kinds_of_writing_names_every_one() -> None:
    places = []
    for path, text in sorted(_texts().items()):
        for word in left_out(text, WORDS):
            lines = [
                str(number)
                for number, line in enumerate(text.splitlines(), 1)
                if any(other in _plain(line) for other in WORDS.values())
            ]
            places.append(f"{path} names no {word}. It names others on lines {', '.join(lines)}")
    assert not places, (
        "each of these names several kinds of writing, but not every one. Read the lines given and "
        "name the kind in each sentence it belongs in, or have it say what holds for all of them. "
        "One mention in a file is enough for this test. docs/changing-the-code.md, under Adding a "
        "kind of writing, says what else no test sees\n" + "\n".join(places)
    )


def test_the_backends_page_has_a_row_for_each_package() -> None:
    page = (REPOSITORY / "backend" / "README.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `(\w+)` \|", page.partition("\n## The packages\n")[2], re.MULTILINE)
    assert rows == sorted(path.parent.name for path in SOURCE.glob("*/__init__.py")), (
        "*The packages* in backend/README.md needs one row for each package under job_board/, in "
        "the order of the alphabet, with what the package is for"
    )
