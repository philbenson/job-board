"""Tests for the check of the samples on the pages.

Each test writes a page into a small invented repository and runs the script there as
its users do, so a change to this repository's own pages or code cannot fail one.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "samples_check.py"

REPOSITORY = {
    "compose.yaml": "services:\n  db:\n    image: postgres:18\n",
    "render.yaml": "services: []\n",
    "Dockerfile": 'FROM node:24\nARG PAGE_KEY=""\n',
    ".github/workflows/checks.yml": (
        "steps:\n"
        "  - run: go run example.com/cmd/linter@2.1.0 ./...\n"
        "  - run: uvx schema-check==0.4.0\n"
    ),
    "backend/.env.example": "",
    "backend/pyproject.toml": "[project]\n",
    "backend/uv.lock": '[[package]]\nname = "certifi"\n\n[[package]]\nname = "pytest"\n',
    "backend/src/job_board/app.py": "LIMIT: int = 5\n\n\ndef create_app():\n    pass\n",
    "backend/src/job_board/settings.py": "class Settings:\n    sign_in_issuer: str\n",
    "backend/src/job_board/scoring/__main__.py": "from job_board.scoring.command import main\n",
    "backend/src/job_board/scoring/command.py": (
        'parser.add_argument("--person")\n'
        'parser.add_argument("again")\n'
        'print("person %d: %d rated, %s", number, scored, "finished")\n'
        'STATE = "unread"\n'
    ),
    "backend/src/job_board/models.py": (
        "class Person(Base):\n"
        '    __tablename__ = "people"\n'
        "    id: Mapped[int]\n"
        "    created_at: Mapped[datetime]\n"
        "\n\n"
        "class Score(Base):\n"
        '    __tablename__ = "scores"\n'
        "    person_id: Mapped[int]\n"
        "    outcome: Mapped[str]\n"
        "    provider: Mapped[str]\n"
        "    CheckConstraint(\"outcome IN ('rated', 'unreadable')\")\n"
    ),
    "backend/src/job_board/table_codes.py": 'PROVIDERS = ("invented",)\n',
    "backend/tests/test_app.py": 'os.environ.get("SHOW_WHAT_IS_SENT")\n',
    "fetcher/go.mod": "module example.com/fetcher\n",
    "fetcher/cmd/fetcher/main.go": 'func main() {\n\tos.Getenv("BOARD_LIST")\n}\n',
    "fetcher/internal/run.go": 'log.Info("board read",\n\t"source", source, "seen", seen)\n',
    "fetcher/internal/run_test.go": 'want := "nobody prints this"\n',
    "fetcher/internal/store/store.go": "package store\n",
    "frontend/package.json": '{"scripts": {"build": "vite build", "test": "vitest"}}\n',
    "frontend/package-lock.json": "{}\n",
    "infra/app/main.tf": (
        'locals {\n  name = "job-board"\n}\n'
        'variable "image_tag" {}\n'
        'resource "aws_sqs_queue" "scoring" {\n'
        '  name = "${local.name}-scoring"\n'
        "}\n"
        'resource "aws_sqs_queue" "failed" {\n'
        '  name = "${local.name}-scoring-failed"\n'
        "}\n"
        'data "aws_ssm_parameter" "url" {\n'
        '  name = "/${local.name}/database-url"\n'
        "}\n"
        'output "queue_address" {}\n'
    ),
    "infra/app/versions.tf": "",
    "tools/hooks.sh": "",
    "tools/words.py": 'parser.add_argument("--all")\n',
}

# For each kind of name: where the sample starts, a line that holds, the same line with
# one name wrong, and what the failure prints of it.
KINDS = [
    ("a folder", "", "cd backend", "cd backends", "backends"),
    ("a folder after another", "backend", "cd ../frontend", "cd ../front", "../front"),
    ("a file given to a program", "", "sh tools/hooks.sh", "sh tools/hook.sh", "tools/hook.sh"),
    (
        "a test",
        "backend",
        "uv run pytest tests/test_app.py",
        "uv run pytest tests/app.py",
        "tests/app.py",
    ),
    (
        "a script's option",
        "",
        "python3 tools/words.py --all",
        "python3 tools/words.py --any",
        "--any",
    ),
    (
        "a module",
        "backend",
        "uv run python -m job_board.scoring",
        "uv run python -m job_board.scores",
        "job_board.scores",
    ),
    (
        "a module's option",
        "backend",
        "uv run python -m job_board.scoring --person 12",
        "uv run python -m job_board.scoring --people 12",
        "--people",
    ),
    (
        "a module's word",
        "backend",
        "uv run python -m job_board.scoring again",
        "uv run python -m job_board.scoring twice",
        "twice",
    ),
    (
        "a package's module",
        "backend",
        "uv run python -m certifi",
        "uv run python -m certify",
        "certify",
    ),
    ("a program of the project", "backend", "uv run pytest", "uv run pytester", "pytester"),
    (
        "the folder of a project",
        "",
        "uv run --project backend pytest",
        "uv run --project frontend pytest",
        "frontend/uv.lock",
    ),
    (
        "a name in a module",
        "backend",
        "uv run python -c 'from job_board.app import LIMIT'",
        "uv run python -c 'from job_board.app import MOST'",
        "MOST",
    ),
    (
        "the application served",
        "backend",
        "uvicorn job_board.app:create_app",
        "uvicorn job_board.app:make_app",
        "make_app",
    ),
    ("a script of the web app", "frontend", "npm run build", "npm run built", "built"),
    (
        "a script after a folder",
        "",
        "npm run build --prefix frontend",
        "npm test --prefix backend",
        "backend/package.json",
    ),
    ("a program in Go", "fetcher", "go run ./cmd/fetcher", "go run ./cmd/fetch", "./cmd/fetch"),
    (
        "a version, for Go",
        "fetcher",
        "go run example.com/cmd/linter@2.1.0 ./...",
        "go run example.com/cmd/linter@2.0.9 ./...",
        "example.com/cmd/linter@2.0.9",
    ),
    (
        "a version, for Python",
        "",
        "uvx schema-check==0.4.0 render.yaml",
        "uvx schema-check==0.3.0 render.yaml",
        "schema-check==0.3.0",
    ),
    (
        "the packages under a folder",
        "fetcher",
        "go test ./internal/store/...",
        "go test ./internal/stores/...",
        "./internal/stores",
    ),
    ("a service", "", "docker compose up -d --wait db", "docker compose up -d --wait dbs", "dbs"),
    (
        "a service before a word that is one too",
        "",
        "docker compose exec db psql -U job_board db",
        "docker compose exec dbs psql -U job_board db",
        "dbs",
    ),
    (
        "a service before a right one",
        "",
        "docker compose restart db",
        "docker compose restart db-old db",
        "db-old",
    ),
    (
        "a service whose log is followed",
        "",
        "docker compose -f compose.yaml logs -f db",
        "docker compose -f compose.yaml logs -f dbs",
        "dbs",
    ),
    (
        "an argument of the image",
        "",
        "docker build --build-arg PAGE_KEY=<key> -t job-board .",
        "docker build --build-arg PAGES_KEY=<key> -t job-board .",
        "PAGES_KEY",
    ),
    (
        "the file of the image",
        "",
        "docker build -f Dockerfile .",
        "docker build -f Dockerfiles .",
        "Dockerfiles",
    ),
    ("a workflow", "", "gh workflow run checks.yml", "gh workflow run check.yml", "check.yml"),
    (
        "a name on AWS",
        "",
        "aws sqs get-queue-url --queue-name job-board-scoring",
        "aws sqs get-queue-url --queue-name job-board-ratings",
        "job-board-ratings",
    ),
    (
        "the start of another name on AWS",
        "",
        "aws logs tail /aws/job-board-scoring-failed",
        "aws logs tail /aws/job-board-scoring-fail",
        "job-board-scoring-fail",
    ),
    (
        "a secret on AWS",
        "",
        "aws ssm get-parameters --names /job-board/database-url",
        "aws ssm get-parameters --names /job-board/database",
        "/job-board/database",
    ),
    (
        "names in a loop",
        "",
        'for n in scoring; do aws logs tail "job-board-$n"; done',
        'for n in scoring rating; do aws logs tail "job-board-$n"; done',
        "job-board-rating",
    ),
    (
        "an output",
        "infra",
        'echo "$(terraform -chdir=app output -raw queue_address)"',
        'echo "$(terraform -chdir=app output -raw queue_url)"',
        "queue_url",
    ),
    (
        "a folder of Terraform",
        "infra",
        "terraform -chdir=app init",
        "terraform -chdir=apps init",
        "apps/versions.tf",
    ),
    (
        "the folder that Terraform is run in",
        "infra",
        "cd app && terraform output -raw queue_address",
        "terraform output -raw queue_address",
        "./versions.tf",
    ),
    (
        "a resource",
        "infra/app",
        "terraform apply -target=aws_sqs_queue.scoring",
        "terraform apply -target=aws_sqs_queue.ratings",
        "aws_sqs_queue.ratings",
    ),
    (
        "a variable of Terraform",
        "infra/app",
        "terraform destroy -var image_tag=x",
        "terraform destroy -var image=x",
        "image",
    ),
    (
        "a setting before a command",
        "fetcher",
        "BOARD_LIST=a go run ./cmd/fetcher",
        "BOARDS=a go run ./cmd/fetcher",
        "BOARDS",
    ),
    (
        "a setting of a test",
        "backend",
        "SHOW_WHAT_IS_SENT=1 uv run pytest",
        "SHOW_WHAT_WAS_SENT=1 uv run pytest",
        "SHOW_WHAT_WAS_SENT",
    ),
    (
        "a setting kept for later",
        "backend",
        "export SIGN_IN_ISSUER",
        "export SIGN_IN",
        "SIGN_IN",
    ),
    (
        "a setting in a file",
        "backend",
        "cat > .env <<END\nSIGN_IN_ISSUER=x\nEND",
        "cat > .env <<END\nISSUER=x\nEND",
        "ISSUER",
    ),
    (
        "a variable in a file",
        "infra/app",
        "cat > a.tfvars <<'END'\nimage_tag = \"x\"\nEND",
        "cat > a.tfvars <<'END'\ntag = \"x\"\nEND",
        "tag",
    ),
    (
        "a path given to git",
        "",
        "git diff <one commit> -- backend/src/",
        "git diff <one commit> -- src/",
        "src/",
    ),
    (
        "a file that is searched",
        "",
        "grep -h '^FROM' Dockerfile",
        "grep -h '^FROM' backend/Dockerfile",
        "backend/Dockerfile",
    ),
    (
        "a column in a command",
        "",
        'docker compose exec db psql -c "SELECT id FROM people"',
        'docker compose exec db psql -c "SELECT name FROM people"',
        "name",
    ),
    (
        "a value in a query",
        "",
        "docker compose exec db psql -c \"DELETE FROM scores WHERE outcome = 'unreadable'\"",
        "docker compose exec db psql -c \"DELETE FROM scores WHERE outcome = 'unread'\"",
        "unread",
    ),
    (
        "a value from a list of codes",
        "",
        "docker compose exec db psql -c \"DELETE FROM scores WHERE provider = 'invented'\"",
        "docker compose exec db psql -c \"DELETE FROM scores WHERE provider = 'imagined'\"",
        "imagined",
    ),
    (
        "a file that is copied",
        "",
        "cp tools/words.py a.py",
        "cp tools/word.py a.py",
        "tools/word.py",
    ),
    (
        "a file that is copied, with no folder before it",
        "backend",
        "cp .env.example .env",
        "cp .env.sample .env",
        ".env.sample",
    ),
    (
        "a file that is moved",
        "",
        "mv tools/words.py a/b.py",
        "mv tools/word.py a/b.py",
        "tools/word.py",
    ),
    ("a file that is shown", "", "cat tools/words.py", "cat tools/word.py", "tools/word.py"),
    (
        "a shorter version",
        "fetcher",
        "go run example.com/cmd/linter@2.1.0 ./...",
        "go run example.com/cmd/linter@2.1 ./...",
        "example.com/cmd/linter@2.1",
    ),
]

# Commands that are right, and hold a word that is easily taken for a name of ours.
RIGHT = [
    ("every package", "fetcher", "go test ./..."),
    ("what a command makes", "fetcher", "go build -o bin/fetcher ./cmd/fetcher"),
    ("where a command writes", "", "sh tools/hooks.sh > temp/said.txt"),
    ("a number before a service", "", "docker compose logs --tail 50 db"),
    ("a number and no service", "", "docker compose logs --tail 50"),
    ("a word for how much of a log", "", "docker compose logs --tail all"),
    ("a word for the form of a list", "", "docker compose ps --format json"),
    ("a word for when to fetch an image", "", "docker compose up -d --pull always"),
    ("a word before the command of compose", "", "docker compose -p trial up -d"),
    ("the file of compose", "", "docker compose -f compose.yaml up -d"),
    ("a file of the computer that is copied", "", "cp -r /tmp/page.txt ~/a.txt temp/"),
    ("a person before a service", "", "docker compose exec -u postgres db psql"),
    ("the value of an option of uv", "backend", "uv run --group dev pytest"),
    ("a file of settings for uv", "backend", "uv run --env-file .env python -m job_board.scoring"),
    ("the value of an option of a script", "", "python3 tools/words.py --all origin"),
    ("a container", "", "docker exec job-board-db-1 pg_dump"),
    ("a container's new name", "", "docker run --name job-board-try job-board"),
    ("another program's version", "", "brew install postgresql@18"),
    ("a function", "", 'docker compose exec db psql -c "SELECT count(*) FROM people"'),
    (
        "a function in a condition",
        "",
        'docker compose exec db psql -c "SELECT id FROM people WHERE created_at > now()"',
    ),
    (
        "a word given to a function",
        "",
        "docker compose exec db psql -c \"SELECT date_trunc('day', created_at) FROM people\"",
    ),
    (
        "other names for a table and a column",
        "",
        'docker compose exec db psql -c "SELECT p.id AS number FROM people p'
        ' JOIN scores AS s ON s.person_id = p.id"',
    ),
]


def git_environment(home: str) -> dict[str, str]:
    """An environment in which git sees only the test's own repository."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update({"HOME": home, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull})
    return environment


def said(start: str) -> str:
    return f"From `{start}/`" if start else "From the repository root"


def sample(body: str, start: str = "", label: str = "sh") -> str:
    """A page of one sample that starts in a folder. The sample's first line is line 5."""
    return f"{said(start)}:\n\n\n```{label}\n{body}\n```\n"


class SamplesTestCase(unittest.TestCase):
    """An invented repository for each class, with one page that each test writes."""

    folder: Path
    repository: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="samples-check-"))
        cls.addClassCleanup(shutil.rmtree, cls.folder)
        cls.repository = cls.folder / "repository"
        for path, content in {**REPOSITORY, "docs/page.md": ""}.items():
            target = cls.repository / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        for command in (["init", "--quiet"], ["add", "."]):
            subprocess.run(
                ["git", *command],
                cwd=cls.repository,
                env=git_environment(str(cls.folder)),
                check=True,
            )

    def run_check(
        self, *arguments: str, folder: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *arguments],
            cwd=folder or self.repository,
            env=git_environment(str(self.folder)),
            capture_output=True,
            text=True,
        )

    def check(self, page: str) -> subprocess.CompletedProcess[str]:
        (self.repository / "docs/page.md").write_text(page, encoding="utf-8")
        result = self.run_check()
        self.assertEqual(result.stderr, "")
        return result

    def assert_holds(self, page: str, samples: int = 0, marked: int = 0, commands: int = 0) -> None:
        result = self.check(page)
        self.assertEqual(
            result.stdout,
            f"samples check: {samples} samples held, {marked} marked, "
            f"{commands} commands in lines of text held, 0 failures\n",
        )
        self.assertEqual(result.returncode, 0)

    def assert_fails(self, page: str, *failures: str) -> None:
        """Each failure is a part of one line of the output, in order, and there is no other."""
        result = self.check(page)
        *lines, last = result.stdout.splitlines()
        self.assertEqual(len(lines), len(failures), result.stdout)
        for line, failure in zip(lines, failures):
            self.assertIn(f" {failure}", line)
        self.assertIn(f", {len(failures)} failures", last)
        self.assertEqual(result.returncode, 1)


class EachKindOfNameTest(SamplesTestCase):
    def test_a_right_name_holds_its_sample(self) -> None:
        for kind, start, right, _wrong, _name in KINDS:
            with self.subTest(kind=kind):
                self.assert_holds(sample(right, start), samples=1)

    def test_a_wrong_name_fails_and_is_printed(self) -> None:
        for kind, start, _right, wrong, name in KINDS:
            with self.subTest(kind=kind):
                self.assert_fails(sample(wrong, start), f"{name}: not found in ")

    def test_a_command_in_a_line_of_text_is_held_by_the_same_table(self) -> None:
        for kind, start, right, wrong, name in KINDS:
            # A loop, a file written line by line and a command inside another are for samples.
            if "\n" in right or right.startswith(("for ", "echo ")):
                continue
            with self.subTest(kind=kind):
                self.assert_holds(f"{said(start)}, `{right}` does it.\n", commands=1)
                self.assert_fails(f"{said(start)}, `{wrong}` does it.\n", f"{name}: not found in ")

    def test_a_right_command_is_let_through(self) -> None:
        for kind, start, command in RIGHT:
            with self.subTest(kind=kind):
                self.assert_holds(sample(f"cd ./{start}\n{command}"), samples=1)

    def test_a_failure_says_the_page_the_line_and_where_it_looked(self) -> None:
        self.assertEqual(
            self.check(sample("cd frontend\nnpm run built")).stdout.splitlines()[0],
            "docs/page.md:6: built: not found in the scripts of frontend/package.json",
        )

    def test_a_service_after_an_option_without_a_value(self) -> None:
        for option in ("-d", "--wait", "--rm", "-T", "-i", "-t", "-it", "--build"):
            with self.subTest(option=option):
                self.assert_fails(sample(f"docker compose run {option} dbs"), "dbs: not found")


class OtherSamplesTest(SamplesTestCase):
    def test_tables_and_columns_of_sql(self) -> None:
        held = (
            "WITH gone AS (DELETE FROM scores WHERE outcome = 'no name here' RETURNING person_id)\n"
            "SELECT person_id FROM gone;"
        )
        self.assert_holds(sample(held, label="sql"), samples=1)
        self.assert_fails(sample(held.replace("scores", "ratings"), label="sql"), "ratings: not")
        self.assert_fails(sample(held.replace("outcome", "result"), label="sql"), "result: not")
        self.assert_fails(
            sample(held.replace("no name here", "unread"), label="sql"), "unread: not"
        )
        # A column of another table is not one of this table.
        self.assert_fails(sample("DELETE FROM people WHERE outcome = 1", label="sql"), "outcome")

    def test_a_line_that_the_fetcher_prints(self) -> None:
        line = 'time=2026-01-31T12:00:00Z level=INFO msg="board read" source=invented seen=4'
        self.assert_holds(sample(line, label="text"), samples=1)
        self.assert_fails(sample(line.replace("board read", "read"), label="text"), "read: not")
        self.assert_fails(sample(line.replace("seen", "saw"), label="text"), "saw: not")
        # What only a test holds, nothing prints.
        self.assert_fails(sample('msg="nobody prints this"', label="text"), "nobody prints this")

    def test_a_line_that_the_service_prints(self) -> None:
        line = "INFO:     job_board.scoring.command: person 1: 25 rated, finished"
        self.assert_holds(sample(line, label="text"), samples=1)
        self.assert_fails(sample(line.replace("rated", "scored"), label="text"), "scored: not")
        self.assert_fails(sample(line.replace("command", "batch"), label="text"), "job_board.sc")

    def test_the_folders_of_a_drawing(self) -> None:
        self.assert_holds(sample("web app <--- service\nfrontend/    backend/", label=""), 1)
        self.assert_fails(sample("web app <--- service\nweb/     backend/", label=""), "web/: not")

    def test_a_sample_inside_a_list_and_one_between_waves(self) -> None:
        self.assert_holds("1. From `backend/`:\n\n   ```sh\n   uv run pytest\n   ```\n", samples=1)
        self.assert_holds("From `backend/`:\n~~~sh\nuv run pytest\n~~~\n", samples=1)


class MarkTest(SamplesTestCase):
    MARK = "<!-- not checked: every name in it is Amazon's -->"

    def test_a_sample_with_no_name_of_ours_needs_a_mark(self) -> None:
        page = sample("aws login")
        self.assert_fails(page, "aws login: no name in this sample was looked up")
        mark = "<!-- Not Checked: every name in it\nis Amazon's -->\n\n```sh"
        self.assert_holds(page.replace("```sh", mark), marked=1)

    def test_a_mark_gives_a_reason(self) -> None:
        for mark in ("<!-- not checked: -->", "<!-- not checked -->"):
            with self.subTest(mark=mark):
                page = sample("cd backend").replace("```sh", f"{mark}\n```sh")
                self.assert_fails(page, f"{mark}: needs a reason")
                page = sample("aws login").replace("```sh", f"{mark}\n```sh")
                self.assert_fails(page, f"{mark}: needs a reason", "aws login: no name")

    def test_a_mark_stands_above_a_sample(self) -> None:
        page = f"{self.MARK}\n\nWords.\n\n" + sample("cd backend")
        self.assert_fails(page, f"{self.MARK}: needs a reason and a sample below it")
        self.assert_fails(f"{self.MARK}\n", f"{self.MARK}: needs a reason and a sample below it")

    def test_a_mark_is_not_kept_above_a_sample_that_is_held(self) -> None:
        page = sample("cd backend").replace("```sh", f"{self.MARK}\n```sh")
        self.assert_fails(page, f"{self.MARK}: the sample below")

    def test_a_sample_in_which_nothing_was_looked_up_says_both_ways_out(self) -> None:
        said = self.check(sample("make all")).stdout
        self.assertIn("write <!-- not checked: why --> above", said)
        self.assertIn("teach tools/samples_check.py the command", said)

    def test_a_wrong_name_fails_in_a_marked_sample_too(self) -> None:
        page = sample("cd backends").replace("```sh", f"{self.MARK}\n```sh")
        self.assert_fails(page, self.MARK, "backends: not found")

    def test_the_form_of_a_mark_can_be_shown_in_a_line_of_text(self) -> None:
        self.assert_holds("Write `<!-- not checked: why -->` above it.\n")


class StartingFolderTest(SamplesTestCase):
    def test_the_nearest_words_above_say_it(self) -> None:
        page = "From `backend/`:\n\nFrom `frontend/`:\n\n```sh\nnpm test\n```\n"
        self.assert_holds(page, samples=1)

    def test_a_page_that_does_not_say_it_fails(self) -> None:
        self.assert_fails("```sh\nnpm test\n```\n", "package.json: the page does not say")
        self.assert_fails("Run `npm test`.\n", "package.json: the page does not say")

    def test_words_of_another_section_do_not_say_it(self) -> None:
        page = "## One\n\nFrom `frontend/`:\n\n## Two\n\n`npm test`\n"
        self.assert_fails(page, "package.json: the page does not say")

    def test_a_heading_and_a_section_above_say_it(self) -> None:
        page = "## The web app, from `frontend/`\n\n### Tests\n\n`npm test`\n"
        self.assert_holds(page, commands=1)

    def test_this_folder_is_the_folder_of_the_page(self) -> None:
        self.assert_fails("From this folder, `sh tools/hooks.sh`.\n", "tools/hooks.sh")

    def test_the_same_terminal_is_where_the_last_sample_ended(self) -> None:
        first = sample("cd frontend")
        second = "```sh\nnpm test\n```\n"
        self.assert_holds(f"{first}\nIn the same terminal:\n\n{second}", samples=2)
        self.assert_fails(f"{first}\n{second}", "package.json")

    def test_a_clone_is_the_root(self) -> None:
        page = sample("git clone https://example.com/any.git\ncd any\ncd backend")
        self.assert_holds(page, samples=1)

    def test_a_command_in_brackets_has_a_folder_of_its_own(self) -> None:
        for command in ("(cd frontend && npm run build)", 'echo "$(cd frontend && npm test)"'):
            with self.subTest(command=command):
                self.assert_holds(sample(f"{command}\ncd backend"), samples=1)
                self.assert_fails(sample(f"{command}\nnpm test"), "package.json: not found")
        self.assert_fails(sample("(cd frontend && npm run built)"), "built: not found")

    def test_a_folder_that_a_page_starts_in_is_there(self) -> None:
        self.assert_fails("Words.\n\nFrom `front/`.\n", "front/: not found")

    def test_a_folder_that_is_missing_is_told_once(self) -> None:
        self.assert_fails(sample("cd front\nnpm test\nnpm run build"), "front: not found")


class CommandInTextTest(SamplesTestCase):
    def test_one_that_names_nothing_of_ours_passes_in_silence(self) -> None:
        self.assert_holds("Never `cd`, `terraform plan`, `git push` or `docker compose stop`.\n")

    def test_a_placeholder_is_no_name(self) -> None:
        self.assert_holds("From `infra/`, `terraform -chdir=<root> init`.\n")
        self.assert_holds("From `backend/`, `uv run pytest <file or test>`.\n", commands=1)
        for start, command, held in (
            ("backend", "uv run python -m job_board.<module>", 1),
            ("backend", "uv run <program>", 1),
            ("frontend", "npm run <script>", 1),
            ("", "gh workflow run <file>", 0),
            ("", "cd <folder>", 0),
        ):
            with self.subTest(command=command):
                self.assert_holds(f"{said(start)}, `{command}`.\n", commands=held)

    def test_an_option_is_the_one_of_its_own_program(self) -> None:
        self.assert_holds("From `backend/`, `uv run pytest -m 'not slow'`.\n", commands=1)

    def test_a_setting_that_our_code_does_not_read_is_a_known_one(self) -> None:
        for known in ("GIT_DIR=/dev/null uv run pytest", "export OLD_DATABASE_URL\nuv sync"):
            with self.subTest(known=known):
                self.assert_holds(sample(known, "backend"), samples=1)
        # Using a name again does not make it right.
        page = sample('export FIRST=1\nuv run pytest "$FIRST"', "backend")
        self.assert_fails(page, "FIRST: not found")
        page = sample("NODE_ENV=production npm run build", "frontend")
        self.assert_fails(page, "NODE_ENV: not found")
        self.assertIn("add it to THEIRS in tools/samples_check.py", self.check(page).stdout)


class FenceTest(SamplesTestCase):
    def test_a_sample_that_is_not_closed(self) -> None:
        self.assert_fails("From `backend/`:\n\n```sh\nuv run pytest\n", "```sh: not read")

    def test_a_line_that_looks_like_the_edge_of_a_sample(self) -> None:
        for edge in ("> ```sh", "- ```sh", "   ```sh title", "1. ~~~"):
            with self.subTest(edge=edge):
                self.assert_fails(f"Words.\n\n{edge}\n", f"{edge.strip()}: not read")

    def test_one_that_is_not_closed_does_not_hide_the_next(self) -> None:
        page = "```sh\ncd one\n\n" + sample("cd backend")
        self.assertIn("docs/page.md:7: ```sh: not read", self.check(page).stdout)

    def test_a_comment_is_not_read_as_a_command(self) -> None:
        self.assert_holds(sample("# it's here; cd backends\ncd backend  # it's ours"), samples=1)

    def test_a_shell_line_that_cannot_be_read(self) -> None:
        self.assert_fails(sample("cd backend\necho 'half"), "cd backend: cannot be read as shell")

    def test_every_label_of_a_shell(self) -> None:
        for label in ("bash", "shell", "console"):
            with self.subTest(label=label):
                self.assert_holds(sample("$ cd backend\n$ uv run pytest", label=label), samples=1)
                self.assert_fails(sample("$ cd backends", label=label), "backends: not")
        first = sample("cd frontend", label="bash")
        self.assert_holds(f"{first}\nIn the same terminal, `npm test`.\n", 1, commands=1)

    def test_what_a_terminal_printed_is_not_read_as_a_command(self) -> None:
        shown = "$ cd backend\nthat's it\n$ uv run \\\n    pytest\ncd backends"
        self.assert_holds(sample(shown, label="console"), samples=1)
        self.assert_fails(sample(shown.replace("pytest", "pytester")), "pytester: not found")

    def test_a_label_with_no_reader_needs_a_mark(self) -> None:
        self.assert_fails(sample("backend: 1", label="yaml"), "backend: 1: no name")


class RunningItTest(SamplesTestCase):
    def test_it_works_from_any_folder_of_the_repository(self) -> None:
        self.check(sample("cd backend"))
        self.assertEqual(self.run_check(folder=self.repository / "docs").returncode, 0)

    def test_it_says_when_it_could_not_run(self) -> None:
        empty = self.folder / "empty"
        empty.mkdir()
        self.assertEqual(self.run_check(folder=empty).returncode, 2)
        self.assertEqual(self.run_check("--tracked").returncode, 2)
        subprocess.run(
            ["git", "init", "--quiet"], cwd=empty, env=git_environment(str(empty)), check=True
        )
        result = self.run_check(folder=empty)
        self.assertEqual(result.returncode, 2)
        self.assertIn("no page", result.stderr)


if __name__ == "__main__":
    unittest.main()
