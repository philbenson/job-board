"""Tests for the notice that the scheduled functions are behind main.

Nothing here asks GitHub anything or opens an issue: ``FakeGitHub`` stands in for the
one function that reaches it, and that function is tried with a stand-in for ``gh``.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from unittest import mock

# unittest's discovery puts this folder on the path as well.
from test_public_check import RepositoryTestCase

TOOLS = Path(__file__).resolve().parents[1]
REPOSITORY = TOOLS.parent
WORKFLOWS = REPOSITORY / ".github" / "workflows"
sys.path.insert(0, str(TOOLS))

import functions_behind  # noqa: E402
import public_check  # noqa: E402

NOW = 1_800_000_000
HOUR = 60 * 60
DAY = 24 * HOUR


class FakeGitHub:
    """Stands in for ``functions_behind.github``, and refuses any request it does not know."""

    def __init__(self) -> None:
        self.runs: list[dict[str, object]] = []
        self.issues: list[dict[str, object]] = []

    def deployed(self, commit: str) -> None:
        self.runs.append({"run_number": len(self.runs) + 1, "head_sha": commit})

    def opened_by(self, login: str, title: str, body: str = "") -> dict[str, object]:
        issue = {
            "number": len(self.issues) + 1,
            "title": title,
            "body": body,
            "state": "open",
            "user": {"login": login},
        }
        self.issues.append(issue)
        return issue

    def open_issues(self) -> list[dict[str, object]]:
        return [issue for issue in self.issues if issue["state"] == "open"]

    def __call__(self, method: str, path: str, fields: Mapping[str, str] | None = None) -> object:
        path, _, query = path.partition("?")
        fields = dict(fields or {})
        if (method, path) == ("GET", "actions/workflows/deploy-aws.yml/runs"):
            assert "branch=main" in query and "status=success" in query, query
            # The newest first, as GitHub lists them, and a page of its own for each, so
            # reading only the first page is noticed.
            pages = [{"workflow_runs": [run]} for run in reversed(self.runs)]
            return pages or [{"workflow_runs": []}]
        if (method, path) == ("GET", "issues"):
            assert "state=open" in query, query
            return [[issue] for issue in self.open_issues()] or [[]]
        if (method, path) == ("POST", "issues"):
            return self.opened_by("github-actions[bot]", **fields)
        if method == "PATCH" and (number := re.fullmatch(r"issues/(\d+)", path)):
            issue = self.issues[int(number[1]) - 1]
            issue.update(fields)
            return issue
        raise AssertionError(f"an unexpected request: {method} {path}")


class NoticeTest(RepositoryTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.github = FakeGitHub()
        self.versions = 0
        for patch in (
            mock.patch.object(functions_behind, "github", self.github),
            mock.patch.dict(os.environ, self.environment, clear=True),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.github.deployed(self.change("backend/src/job_board/titles.py", 9 * DAY))

    def change(self, path: str, age: int) -> str:
        """Commit a new version of a file, so long before now, and give the commit."""
        self.versions += 1
        self.write(path, f"version {self.versions}\n")
        self.git("add", path)
        self.commit("change a file", GIT_COMMITTER_DATE=f"{NOW - age} +0000")
        return self.head()

    def look(self, later: int = 0) -> str:
        return functions_behind.look(self.repository, NOW + later)

    def short(self, commit: str) -> str:
        return self.git("rev-parse", "--short", commit)

    def test_an_old_change_opens_one_issue_and_a_second_look_leaves_it(self) -> None:
        self.change("backend/src/job_board/titles.py", 2 * DAY)
        self.look()
        [issue] = self.github.open_issues()
        self.assertEqual(issue["title"], "The functions on AWS are behind main")
        first = dict(issue)

        self.change("fetcher/main.go", HOUR)
        self.assertIn("already", self.look())
        self.assertEqual(self.github.issues, [first])

    def test_the_whole_text_that_is_sent(self) -> None:
        deployed = self.head()
        self.change("backend/src/job_board/titles.py", 2 * DAY)
        self.change("fetcher/go.mod", 2 * DAY)
        self.change("fetcher/internal/run/run.go", HOUR)
        self.look()
        [issue] = self.github.open_issues()
        self.assertEqual(
            issue["body"],
            f"""\
The scheduled functions on AWS run older code than `main`. The web service takes each change by \
itself and the functions do not, so for now the two may follow different rules.

When this issue was opened, the functions ran `{self.short(deployed)}` and `main` was at \
`{self.short("HEAD")}`. Of the files that the functions are made of, 3 differed:

- `backend/src`: 1
- `fetcher`: 2

To bring the functions up to date, first check that the web service already runs the newest \
code: *Deploying a change* in `infra/README.md` says how. Then run the workflow **deploy to AWS** \
on `main`:

```sh
gh workflow run deploy-aws.yml --ref main
```

This issue closes by itself. The workflow **functions behind** compares the functions with \
`main` once a day, and closes it when no change has been waiting for more than a day.
""",
        )

    def test_the_text_holds_nothing_private(self) -> None:
        held_by_the_run = {
            "AWS_DEPLOY_ROLE_ARN": "arn:aws:iam::123456789012:role/made-up-role",
            "TERRAFORM_STATE_BUCKET": "made-up-bucket-123456789012",
            "GREENHOUSE_BOARDS": "made-up-company",
            "GH_TOKEN": "made-up-token",
            "GH_REPO": "made-up-owner/made-up-repository",
        }
        for path in functions_behind.MADE_OF:
            self.change(f"{path}/a-file-named-after-somebody.py", 2 * DAY)
        with mock.patch.dict(os.environ, held_by_the_run):
            self.look()
        [issue] = self.github.open_issues()
        text = f"{issue['title']}\n{issue['body']}"

        self.assertEqual(public_check.scan_text(text, "issue"), [])
        self.assertNotRegex(text, r"made-up|somebody|arn:|://|www\.|@|\d{12}")
        for identity in ("Test Author", "Test Committer"):
            self.assertNotIn(identity, text)

    def test_the_issue_closes_when_nothing_differs_any_more(self) -> None:
        self.change("infra/app/queue.tf", 2 * DAY)
        self.look()
        self.github.deployed(self.head())
        self.look()
        self.assertEqual(self.github.open_issues(), [])

        self.change("infra/app/queue.tf", 2 * DAY)
        self.look()
        self.assertEqual([issue["number"] for issue in self.github.open_issues()], [2])

    def test_the_issue_closes_after_a_deployment_though_more_was_merged_since(self) -> None:
        self.change("backend/src/job_board/titles.py", 2 * DAY)
        self.look()
        deployed = self.head()
        self.github.deployed(deployed)
        self.change("backend/src/job_board/titles.py", HOUR)
        self.assertIn("Closed issue 1", self.look())
        self.assertEqual(self.github.open_issues(), [])

        self.look(later=7 * DAY)
        [issue] = self.github.open_issues()
        self.assertEqual(issue["number"], 2)
        self.assertIn(f"the functions ran `{self.short(deployed)}`", str(issue["body"]))

    def test_somebody_elses_issue_of_the_same_title_is_neither_counted_nor_closed(self) -> None:
        theirs = self.github.opened_by("somebody", functions_behind.TITLE)
        self.change("backend/uv.lock", 2 * DAY)
        self.look()
        self.assertEqual(len(self.github.open_issues()), 2)

        self.github.deployed(self.head())
        self.look()
        self.assertEqual(self.github.open_issues(), [theirs])

    def test_what_the_functions_are_not_made_of_is_no_reason(self) -> None:
        for path in (
            "frontend/src/App.tsx",
            "backend/tests/test_titles.py",
            "backend/migrations/versions/0001_tables.py",
            "backend/README.md",
            "fetcher/README.md",
            "fetcher/internal/run/run_test.go",
            "fetcher/internal/lever/testdata/board.json",
            "fetcher/internal/testdb/testdb.go",
            "fetcher/cmd/fetcher/main.go",
            "infra/app/tests/app.tftest.hcl",
            "infra/bootstrap/deploy_role.tf",
        ):
            self.change(path, 2 * DAY)
        self.assertIn("Nothing", self.look())
        self.assertEqual(self.github.issues, [])

    def test_a_change_of_the_last_day_waits(self) -> None:
        self.change("backend/src/job_board/titles.py", HOUR)
        self.assertIn("less than a day", self.look())
        self.assertEqual(self.github.issues, [])

    def test_a_change_that_was_taken_back_does_not_count(self) -> None:
        self.change("fetcher/go.mod", 8 * DAY)
        self.github.deployed(self.head())
        self.change("fetcher/go.mod", 5 * DAY)
        self.git("checkout", "HEAD~1", "--", "fetcher/go.mod")
        self.commit("take it back", GIT_COMMITTER_DATE=f"{NOW - 4 * DAY} +0000")
        self.change("backend/uv.lock", HOUR)
        self.assertIn("less than a day", self.look())
        self.assertEqual(self.github.issues, [])

    def test_a_branch_counts_from_its_merge(self) -> None:
        main = self.head()
        branch = self.change("backend/src/job_board/titles.py", 5 * DAY)
        for merged, issues in ((HOUR, 0), (2 * DAY, 1)):
            with self.subTest(merged=merged):
                merge = self.git(
                    *("commit-tree", f"{branch}^{{tree}}", "-p", main, "-p", branch, "-m", "merge"),
                    environment={
                        **self.environment,
                        "GIT_COMMITTER_DATE": f"{NOW - merged} +0000",
                    },
                )
                self.git("update-ref", "HEAD", merge)
                self.look()
                self.assertEqual(len(self.github.open_issues()), issues)

    def test_a_deployment_never_made_is_said_in_the_log_alone(self) -> None:
        self.github.runs.clear()
        self.change("backend/src/job_board/titles.py", 2 * DAY)
        self.assertIn("No deployment", self.look())
        self.assertEqual(self.github.issues, [])

    def test_with_no_run_left_a_change_of_the_last_90_days_opens_the_issue(self) -> None:
        self.change("backend/uv.lock", 95 * DAY)
        self.change("backend/src/job_board/titles.py", 30 * DAY)
        self.change("fetcher/go.mod", HOUR)
        self.github.runs.clear()
        self.assertIn("Opened issue 1", self.look())
        [issue] = self.github.open_issues()
        self.assertTrue(
            str(issue["body"]).startswith(
                f"""\
No deployment of the scheduled functions on AWS has succeeded in the last 90 days. GitHub keeps no \
record of an older one, so which code they run is not known here. The web service takes each \
change by itself and the functions do not, so for now the two may follow different rules.

When this issue was opened, `main` was at `{self.short("HEAD")}`. Of the files that the functions \
are made of, 2 had changed in those 90 days:

- `backend/src`: 1
- `fetcher`: 1

To bring the functions up to date, """
            ),
            issue["body"],
        )
        self.assertIn("already", self.look())

    def test_with_no_run_left_a_quiet_main_opens_nothing(self) -> None:
        self.change("backend/uv.lock", 95 * DAY)
        self.github.runs.clear()
        self.assertIn("No deployment succeeded in the last 90 days", self.look())
        self.change("backend/uv.lock", HOUR)
        self.assertIn("less than a day", self.look())
        self.assertEqual(self.github.issues, [])

    def test_with_no_run_left_a_branch_counts_from_its_merge(self) -> None:
        self.github.runs.clear()
        main = self.change("backend/uv.lock", 100 * DAY)
        branch = self.change("backend/src/job_board/titles.py", 95 * DAY)
        merge = self.git(
            *("commit-tree", f"{branch}^{{tree}}", "-p", main, "-p", branch, "-m", "merge"),
            environment={**self.environment, "GIT_COMMITTER_DATE": f"{NOW - 30 * DAY} +0000"},
        )
        self.git("update-ref", "HEAD", merge)
        self.assertIn("Opened issue 1", self.look())

    def test_an_issue_stays_open_until_a_deployment_though_its_change_grows_old(self) -> None:
        deployed = self.change("backend/uv.lock", 100 * DAY)
        self.github.deployed(deployed)
        self.change("backend/uv.lock", 95 * DAY)
        self.look()
        self.assertEqual(len(self.github.open_issues()), 1)

        self.github.runs.clear()
        self.assertIn("Issue 1 stays open", self.look())
        self.assertEqual(len(self.github.open_issues()), 1)

    def test_a_deployed_commit_that_main_no_longer_holds_is_said_at_once(self) -> None:
        kept = self.head()
        taken_off = self.change("backend/src/job_board/titles.py", 3 * HOUR)
        self.github.deployed(taken_off)
        self.git("update-ref", "HEAD", kept)
        for commit, change in ((taken_off, False), (taken_off, True), ("1" * 40, True)):
            with self.subTest(commit=commit, change=change):
                self.github.issues.clear()
                self.github.deployed(commit)
                if change:
                    self.change("backend/src/job_board/titles.py", HOUR)
                self.assertIn("Opened issue 1", self.look())
                [issue] = self.github.open_issues()
                self.assertTrue(
                    str(issue["body"]).startswith(
                        f"""\
The scheduled functions on AWS run code that `main` does not hold. The web service runs `main`, so \
for now the two may follow different rules.

When this issue was opened, the functions ran `{commit[:7]}`, and `main` was at \
`{self.short("HEAD")}` without that commit in its history.

To bring the functions up to date, """
                    ),
                    issue["body"],
                )
                self.assertIn("already", self.look())

    def test_a_deployed_change_that_its_merge_left_out_is_said_at_once(self) -> None:
        main = self.head()
        deployed = self.change("backend/src/job_board/titles.py", 3 * HOUR)
        self.github.deployed(deployed)
        merge = self.git("commit-tree", f"{main}^{{tree}}", "-p", main, "-p", deployed, "-m", "x")
        self.git("update-ref", "HEAD", merge)
        self.assertIn("Opened issue 1", self.look())

    def run_main(self, in_a_workflow: str = "true") -> tuple[int, str, str]:
        output, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(Path, "cwd", return_value=self.repository),
            mock.patch("time.time", return_value=NOW),
            mock.patch.dict(os.environ, {"GITHUB_ACTIONS": in_a_workflow}),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            return functions_behind.main(), output.getvalue(), errors.getvalue()

    def test_being_behind_is_no_failure(self) -> None:
        self.change("backend/src/job_board/titles.py", 2 * DAY)
        status, output, _ = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn("Opened issue 1", output)

    def test_a_run_by_hand_opens_nothing(self) -> None:
        self.change("backend/src/job_board/titles.py", 2 * DAY)
        status, _, errors = self.run_main(in_a_workflow="")
        self.assertEqual((status, self.github.issues), (2, []))
        self.assertIn("Actions page", errors)

    def test_a_look_that_could_not_be_made_fails(self) -> None:
        (self.repository / ".git" / "HEAD").unlink()
        status, output, errors = self.run_main()
        self.assertEqual((status, output), (2, ""))
        self.assertIn("git rev-parse failed", errors)

    def test_a_copy_that_holds_part_of_the_history_is_refused(self) -> None:
        # In such a copy a deployed commit could be missing though main holds it.
        self.write(".git/shallow", f"{self.head()}\n")
        status, output, errors = self.run_main()
        self.assertEqual((status, output), (2, ""))
        self.assertIn("part of main's history", errors)


class RequestTest(unittest.TestCase):
    """``github`` itself, with a program in place of ``gh`` that answers what it was given."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program = Path(folder.name) / "gh"
        self.answer("import json, sys; print(json.dumps(sys.argv[1:]))")
        path = mock.patch.dict(os.environ, {"PATH": folder.name})
        path.start()
        self.addCleanup(path.stop)

    def answer(self, code: str) -> None:
        self.program.write_text(f"#!{sys.executable}\n{code}\n")
        self.program.chmod(0o700)

    def test_a_question_asks_for_every_page(self) -> None:
        self.assertEqual(
            functions_behind.github("GET", "issues?state=open"),
            [
                *("api", "--method=GET", "repos/{owner}/{repo}/issues?state=open"),
                *("--paginate", "--slurp"),
            ],
        )

    def test_a_change_sends_its_fields_as_they_are(self) -> None:
        self.assertEqual(
            functions_behind.github("POST", "issues", {"title": "a = b", "body": "@file\n"}),
            [
                *("api", "--method=POST", "repos/{owner}/{repo}/issues"),
                *("--raw-field=title=a = b", "--raw-field=body=@file\n"),
            ],
        )

    def test_a_refusal_is_no_answer(self) -> None:
        self.answer("import sys; sys.exit('gh: Not Found (HTTP 404)')")
        with self.assertRaisesRegex(functions_behind.CannotLook, "gh api GET failed: .*404"):
            functions_behind.github("GET", "issues")


class RepositoryAgreesTest(unittest.TestCase):
    """What the script and its workflow name is what this repository has."""

    def test_each_place_looked_at_is_there(self) -> None:
        # A folder that was renamed would otherwise never differ again.
        for path in functions_behind.MADE_OF:
            self.assertTrue((REPOSITORY / path).exists(), path)

    def test_all_that_the_deployment_names_is_looked_at(self) -> None:
        deployment = f".github/workflows/{functions_behind.DEPLOYMENT_FILE}"
        steps = (REPOSITORY / deployment).read_text()
        named = re.findall(r"(?:working-directory:|go-version-file:|--file) (\S+)", steps)
        [image] = re.findall(r"--file (\S+)", steps)
        copied = re.findall(
            r"^COPY (?!--from)(.+) \S+$", (REPOSITORY / image).read_text(), re.MULTILINE
        )
        self.assertTrue(copied)
        folder = Path(image).parent
        for path in (
            *(deployment, *named, f"{image}.dockerignore"),
            *(f"{folder}/{path}" for line in copied for path in line.split()),
        ):
            with self.subTest(path=path):
                self.assertTrue(
                    any(f"{path}/".startswith(f"{place}/") for place in functions_behind.MADE_OF)
                )

    def test_of_the_fetcher_only_what_the_function_is_built_from_is_looked_at(self) -> None:
        built, unread = set(), {"fetcher/cmd/fetcher-lambda"}
        while unread:
            package = unread.pop()
            built.add(package)
            for file in (REPOSITORY / package).glob("*.go"):
                if not file.name.endswith("_test.go"):
                    imports = re.findall(r'"[^"]+/job-board/(fetcher/[^"]+)"', file.read_text())
                    unread |= set(imports) - built
        looked_at = subprocess.run(
            [
                *("git", "ls-files", "-z", "--"),
                *functions_behind.MADE_OF,
                *functions_behind.LEFT_OUT,
            ],
            cwd=REPOSITORY,
            env={name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split("\0")
        folders = {str(Path(file).parent) for file in looked_at if file.endswith(".go")}
        self.assertEqual(folders, built)

    def test_the_workflows_are_called_what_the_issue_says(self) -> None:
        deployment = (WORKFLOWS / functions_behind.DEPLOYMENT_FILE).read_text()
        self.assertTrue(deployment.startswith(f"name: {functions_behind.DEPLOYMENT_NAME}\n"))
        daily_look = (WORKFLOWS / "functions-behind.yml").read_text()
        self.assertTrue(daily_look.startswith("name: functions behind\n"))

    def test_the_workflow_may_do_no_more_than_it_needs(self) -> None:
        workflow = (WORKFLOWS / "functions-behind.yml").read_text()
        granted = re.findall(r"^ *([a-z-]+): (?:read|write)\b", workflow, re.MULTILINE)
        self.assertEqual(sorted(granted), ["actions", "contents", "issues"])
        self.assertNotIn("environment:", workflow)

    def test_the_workflow_only_asks_whether_the_role_is_named(self) -> None:
        # GitHub writes each value that a job's `if` reads into a log anyone can download.
        workflow = (WORKFLOWS / "functions-behind.yml").read_text()
        reads = [line.strip() for line in workflow.splitlines() if "vars." in line]
        self.assertEqual(reads, ["set-up: ${{ vars.AWS_DEPLOY_ROLE_ARN != '' }}"])


if __name__ == "__main__":
    unittest.main()
