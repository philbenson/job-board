"""What is built and deployed is what was checked, as the files that say so agree.

Render deploys a commit that changes a path in ``render.yaml``. GitHub builds the
image on a branch that changes a path in ``image.yml``. Both lists are to name what
``.dockerignore`` lets into the image, and nothing compares them but this.
"""

import re
from pathlib import Path

REPOSITORY = Path(__file__).parents[2]
WORKFLOWS = REPOSITORY / ".github" / "workflows"

# These two shape the image and are not copied into it.
SHAPE_THE_IMAGE = {"Dockerfile", ".dockerignore"}
# These two only the image's own check uses.
ONLY_THE_CHECK = {"backend/tests/pdf_files.py", ".github/workflows/image.yml"}


def let_into_the_image() -> set[str]:
    """The paths ``.dockerignore`` lets in, a folder written as ``folder/**``."""
    lines = (REPOSITORY / ".dockerignore").read_text().splitlines()
    named = [line.removeprefix("!") for line in lines if line.startswith("!")]
    return {f"{path}**" if path.endswith("/") else path for path in named}


def paths_listed_in(file: Path) -> list[str]:
    """The entries of the one ``paths:`` list of a YAML file, without its comments."""
    lists = re.findall(r"^ *paths:\n((?: *(?:- |#).*\n)+)", file.read_text(), re.MULTILINE)
    assert len(lists) == 1, f"{file.name} should hold one list of paths"
    return re.findall(r'^ *- "?([^"\n]+)"?$', lists[0], re.MULTILINE)


def test_render_deploys_a_commit_that_changes_what_the_image_is_made_of() -> None:
    listed = paths_listed_in(REPOSITORY / "render.yaml")

    assert sorted(listed) == sorted(let_into_the_image() | SHAPE_THE_IMAGE)


def test_the_image_is_checked_when_what_it_is_made_of_changes() -> None:
    listed = paths_listed_in(WORKFLOWS / "image.yml")

    assert sorted(listed) == sorted(let_into_the_image() | SHAPE_THE_IMAGE | ONLY_THE_CHECK)
