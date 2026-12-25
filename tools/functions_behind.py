#!/usr/bin/env python3
"""Keep one issue open while a change to the scheduled functions waits to be deployed.

The web service deploys each change to main by itself, and the functions only when a
person runs their workflow, so the two can follow different rules for as long as that
is forgotten. The functions-behind workflow runs this once a day, in a checkout of
main with its whole history. It compares main with the commit of the last deployment
that succeeded, by git and by GitHub's list of runs, and asks nothing of AWS.

Anyone can read the issue, so it holds two short commit hashes, counts, names from
MADE_OF and how to start the deployment, and nothing else about the change or the
account. The log can be read as well, and names no changed file either.

Exit codes: 0 when it could look, whatever it found, and 2 when it could not. A run
counts as a check on main's newest commit, and Render deploys no commit with a failed
check, so being behind is not a failure.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

TITLE = "The functions on AWS are behind main"
DEPLOYMENT_FILE = "deploy-aws.yml"
DEPLOYMENT_NAME = "deploy to AWS"
# Who GitHub says opened an issue that a workflow opened with its own token. Anyone
# may open an issue here under any title, so the title alone does not make it ours.
OPENED_BY = "github-actions[bot]"

# What a deployment builds the functions from, and the workflow that deploys them.
MADE_OF = (
    f".github/workflows/{DEPLOYMENT_FILE}",
    "backend/functions.Dockerfile",
    "backend/functions.Dockerfile.dockerignore",
    "backend/pyproject.toml",
    "backend/uv.lock",
    "backend/src",
    "fetcher",
    "infra/app",
)
# What is in those folders and in no function.
LEFT_OUT = (
    ":(exclude,glob)**/*.md",
    ":(exclude,glob)fetcher/**/*_test.go",
    ":(exclude,glob)fetcher/**/testdata/**",
    ":(exclude)fetcher/internal/testdb",
    ":(exclude)fetcher/cmd/fetcher",  # the program that is run by hand
    ":(exclude)infra/app/tests",
)

# Time for the owner to deploy a change before being told of it.
WAIT_SECONDS = 24 * 60 * 60


class CannotLook(Exception):
    """GitHub or git did not answer, so whether the functions are behind is not known."""


def _run(name: str, *command: str, folder: Path | None = None) -> str:
    result = subprocess.run(command, cwd=folder, capture_output=True, text=True)
    if result.returncode != 0:
        raise CannotLook(f"{name} failed: {result.stderr.strip()}")
    return result.stdout


def github(method: str, path: str, fields: Mapping[str, str] | None = None) -> Any:
    """What GitHub's API answers about this repository; a GET gives a list of all its pages."""
    options = [f"--raw-field={name}={value}" for name, value in (fields or {}).items()]
    if method == "GET":
        options += ["--paginate", "--slurp"]
    address = f"repos/{{owner}}/{{repo}}/{path}"  # gh fills in the two names
    answer = _run(f"gh api {method}", "gh", "api", f"--method={method}", address, *options)
    return json.loads(answer)


def _git(repository: Path, command: str, *arguments: str) -> str:
    return _run(f"git {command}", "git", command, *arguments, folder=repository)


def _deployed_commit() -> str | None:
    """The commit of the last deployment that succeeded, or None before the first."""
    pages = github(
        "GET", f"actions/workflows/{DEPLOYMENT_FILE}/runs?branch=main&status=success&per_page=100"
    )
    runs = [run for page in pages for run in page["workflow_runs"]]
    return max(runs, key=lambda run: run["run_number"])["head_sha"] if runs else None


def _our_open_issues() -> list[int]:
    pages = github("GET", "issues?state=open&per_page=100")
    return [
        issue["number"]
        for page in pages
        for issue in page
        if issue["title"] == TITLE and issue["user"]["login"] == OPENED_BY
    ]


def _body(deployed: str, newest: str, counts: Mapping[str, int]) -> str:
    places = "\n".join(f"- `{place}`: {count}" for place, count in counts.items())
    return f"""\
The scheduled functions on AWS run older code than `main`. The web service takes each change by \
itself and the functions do not, so for now the two may follow different rules.

When this issue was opened, the functions ran `{deployed}` and `main` was at `{newest}`. Of the \
files that the functions are made of, {sum(counts.values())} differed:

{places}

To bring the functions up to date, first check that the web service already runs the newest \
code: *Deploying a change* in `infra/README.md` says how. Then run the workflow \
**{DEPLOYMENT_NAME}** on `main`:

```sh
gh workflow run {DEPLOYMENT_FILE} --ref main
```

This issue closes by itself. The workflow **functions behind** compares the functions with \
`main` once a day, and closes it when no change has been waiting for more than a day.
"""


def look(repository: Path, now: float) -> str:
    """Open the issue, leave it or close it, and say in one line what was found and done.

    ``now`` is in seconds since 1970. The checked-out commit is taken for main's newest.
    """
    deployed = _deployed_commit()
    if deployed is None:
        return "No deployment has succeeded yet, so there is nothing to compare."

    since = f"{deployed}..HEAD"
    listing = _git(
        repository, "diff", "--name-only", "--no-renames", "-z", since, "--", *MADE_OF, *LEFT_OUT
    )
    files = listing.split("\0")[:-1]
    found = "Nothing that the functions are made of differs from main."
    late = False
    if files:
        # Of these files alone, so a change that was taken back does not count. Only
        # merges into main are read, so neither do the older commits of a branch.
        names = [f":(literal){file}" for file in files]
        times = _git(repository, "log", "--first-parent", "--format=%ct", since, "--", *names)
        late = now - min(map(int, times.split())) > WAIT_SECONDS
        age = "more" if late else "less"
        found = f"Files that differ from main: {len(files)}, the oldest change {age} than a day old."

    ours = _our_open_issues()
    if not late:
        # An issue left open here would keep the next one from being opened, and only a
        # new one tells the owner anything.
        for number in ours:
            github("PATCH", f"issues/{number}", {"state": "closed"})
        return found + "".join(f" Closed issue {number}." for number in ours)
    if ours:
        return f"{found} Issue {ours[0]} says so already."

    counts = {place: sum(f"{file}/".startswith(f"{place}/") for file in files) for place in MADE_OF}
    body = _body(
        deployed=_git(repository, "rev-parse", "--short", deployed).strip(),
        newest=_git(repository, "rev-parse", "--short", "HEAD").strip(),
        counts={place: count for place, count in counts.items() if count},
    )
    issue = github("POST", "issues", {"title": TITLE, "body": body})
    return f"{found} Opened issue {issue['number']}."


def main() -> int:
    # Elsewhere gh is signed in as a person, whose issue the workflow would not know
    # for its own and would never close.
    if os.environ.get("GITHUB_ACTIONS") != "true":
        print("functions behind: start this workflow from the Actions page", file=sys.stderr)
        return 2
    try:
        print(look(Path.cwd(), time.time()))
    except CannotLook as error:
        print(f"functions behind: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
