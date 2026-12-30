"""What is built and deployed is what was checked, as the files that say so agree.

Render deploys a commit that changes a path in ``render.yaml``. GitHub builds the
image on a branch that changes a path in ``image.yml``. Both lists are to name what
``.dockerignore`` lets into the image, and nothing compares them but this.
"""

import re
from pathlib import Path

from repository_paths import REPOSITORY

WORKFLOWS = REPOSITORY / ".github" / "workflows"

# These two shape the image and are not copied into it.
SHAPE_THE_IMAGE = {"Dockerfile", ".dockerignore"}
# These two only the image's own check uses.
ONLY_THE_CHECK = {"backend/tests/pdf_files.py", ".github/workflows/image.yml"}
# All that .dockerignore keeps out: everything at first, then these wherever they are.
KEPT_OUT = ["*", "**/.env", "**/.env.*", "**/__pycache__/", "**/.DS_Store"]


def let_into_the_image() -> set[str]:
    """The paths ``.dockerignore`` lets in, a folder written as ``folder/**``."""
    lines = (REPOSITORY / ".dockerignore").read_text().splitlines()
    rules = [line for line in lines if line.strip() and not line.startswith("#")]
    # Any other could take back part of what a line above it lets in.
    assert [rule for rule in rules if not rule.startswith("!")] == KEPT_OUT
    named = [rule.removeprefix("!") for rule in rules if rule.startswith("!")]
    return {f"{path}**" if path.endswith("/") else path for path in named}


def paths_listed_in(file: Path) -> list[str]:
    """The entries of the one ``paths:`` list of a YAML file, without its comments."""
    lists = re.findall(r"^ *paths:\n((?: *(?:[-#].*)?\n)+)", file.read_text(), re.MULTILINE)
    assert len(lists) == 1, f"{file.name} should hold one list of paths"
    lines = [line.strip() for line in lists[0].splitlines()]
    entries = []
    for line in lines:
        if line.startswith("-"):
            entry = re.fullmatch(r"""- (?:"([^"]+)"|([^\s"'#]+))(?: +#.*)?""", line)
            assert entry, f"{file.name}: this test cannot read the entry {line}"
            entries.append(entry[1] or entry[2])
    return entries


def test_render_deploys_a_commit_that_changes_what_the_image_is_made_of() -> None:
    listed = paths_listed_in(REPOSITORY / "render.yaml")

    assert sorted(listed) == sorted(let_into_the_image() | SHAPE_THE_IMAGE)
    # Render leaves out a path named there even where the list above names it too.
    assert "ignoredPaths" not in (REPOSITORY / "render.yaml").read_text()


def test_the_image_is_checked_when_what_it_is_made_of_changes() -> None:
    listed = paths_listed_in(WORKFLOWS / "image.yml")

    assert sorted(listed) == sorted(let_into_the_image() | SHAPE_THE_IMAGE | ONLY_THE_CHECK)


def test_every_check_installs_with_the_uv_that_the_images_do() -> None:
    images = [REPOSITORY / "Dockerfile", REPOSITORY / "backend" / "functions.Dockerfile"]
    [in_one, in_the_other] = [
        re.findall(r"^FROM ghcr\.io/astral-sh/uv:(\S+)@(\S+) AS uv$", image.read_text(), re.M)
        for image in images
    ]
    assert in_one == in_the_other
    [(version, _digest)] = in_one

    # Without a version, the action installs the newest there is that day.
    in_checks = {
        workflow.name: re.findall(
            r'uses: astral-sh/setup-uv@.*\n(?: +with:\n +version: "([^"]+)")?', workflow.read_text()
        )
        for workflow in WORKFLOWS.glob("*.yml")
    }
    used = {name: versions for name, versions in in_checks.items() if versions}
    assert "backend.yml" in used
    assert all(set(versions) == {version} for versions in used.values()), used


def test_naming_any_one_source_is_enough_to_deploy_and_to_start_the_fetcher() -> None:
    """A source missing from either check is refused where it is the only one named."""
    functions = (REPOSITORY / "infra" / "app" / "functions.tf").read_text()
    [every_list] = re.findall(r"^  every_list = \{\n(.*?)^  \}$", functions, re.M | re.S)
    names = re.findall(r"^ +([A-Z_]+) += var\.", every_list, re.M)
    assert "JOBICY_GEO" in names

    workflow = (WORKFLOWS / "deploy-aws.yml").read_text()
    [counted] = re.findall(r"^ +A_LIST_IS_SET: \$\{\{ (.+) \}\}$", workflow, re.M)
    a_list_is_set = r"(?:secrets|vars)\.(\w+) != ''"
    compared = [re.fullmatch(a_list_is_set, one) for one in counted.split(" || ")]
    assert sorted(match[1] for match in compared if match) == sorted(names)

    settings = REPOSITORY / "fetcher" / "internal" / "settings" / "settings.go"
    check = r"if strings\.TrimSpace\(\s*(getenv.+?)\) =="  # over several lines, if it is wrapped
    [counted] = re.findall(check, settings.read_text(), re.S)
    assert sorted(re.findall(r'getenv\("(\w+)"\)', counted)) == sorted(names)
