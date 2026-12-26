"""Tests for the public-content check.

Every positive case is assembled at run time from pieces (see ``joined``), so
this file never holds a complete finding itself and the check passes over it
like any other tracked file. The private-name rule is tested with a made-up
name and hashes computed here: the real name appears nowhere in this file.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
REPOSITORY = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import public_check  # noqa: E402

SCRIPT = TOOLS / "public_check.py"
NO_COMMIT = "0" * 40
# What git writes under the scissors line when the editor also shows the diff.
CUT_NOTE = (
    "# Do not modify or remove the line above.",
    "# Everything below it will be ignored.",
)

MADE_UP_NAME = ("alpha", "bravo", "charlie")
MADE_UP_HASHES = frozenset(
    hashlib.sha256(separator.join(MADE_UP_NAME).encode()).hexdigest() for separator in ("-", "")
)


def joined(*parts: str) -> str:
    """Assemble a test value from pieces that are each harmless alone."""
    return "".join(parts)


def scan(text: str) -> list[public_check.Finding]:
    return public_check.scan_text(
        text, "sample.txt", name_hashes=MADE_UP_HASHES, name_words=len(MADE_UP_NAME)
    )


def rules(text: str) -> list[str]:
    return [finding.rule for finding in scan(text)]


class PrivateNameTest(unittest.TestCase):
    def test_finds_every_spelling(self) -> None:
        spellings = [
            "alpha-bravo-charlie",
            "alpha_bravo_charlie",
            "Alpha Bravo Charlie",
            "ALPHA-bravo_Charlie",
            "AlphaBravoCharlie",
            "alphabravo-charlie",
            "alpha bravocharlie",
            "see ../alpha-bravo-charlie/plans/first.md",
            "alpha_bravo.charlie",
        ]
        for spelling in spellings:
            with self.subTest(spelling=spelling):
                self.assertEqual(rules(spelling), ["private-name"])

    def test_ignores_near_misses(self) -> None:
        for text in [
            "alpha bravo delta",
            "alpha-bravo",
            "bravo charlie alpha",
            "alphabet bravo charlie",
            "alpha\nbravo\ncharlie",
            "# alpha-bravo\n\n## Charlie\n",
            "alpha-bravo\r\ncharlie",
        ]:
            with self.subTest(text=text):
                self.assertEqual(rules(text), [])

    def test_never_prints_the_name(self) -> None:
        findings = scan("notes live in Alpha_Bravo_Charlie/plans")
        self.assertEqual(len(findings), 1)
        printed = str(findings[0]).lower()
        for word in MADE_UP_NAME:
            self.assertNotIn(word, printed)

    def test_a_path_is_printed_with_the_name_masked(self) -> None:
        findings = public_check.scan_path(
            "docs/Alpha_Bravo_Charlie/plan.md",
            name_hashes=MADE_UP_HASHES,
            name_words=len(MADE_UP_NAME),
        )
        self.assertEqual(
            [str(finding) for finding in findings],
            ["docs/***/plan.md (path): private-name: (withheld)"],
        )

    def test_reports_the_line_the_name_starts_on(self) -> None:
        findings = scan("first line\nsecond alpha-bravo-charlie\n")
        self.assertEqual(findings[0].location, "sample.txt:2")

    def test_the_default_hashes_are_two_and_not_the_made_up_name(self) -> None:
        self.assertEqual(len(public_check.PRIVATE_NAME_HASHES), 2)
        self.assertEqual(public_check.scan_text("alpha-bravo-charlie", "sample.txt"), [])


class MaskTest(unittest.TestCase):
    def mask(self, text: str) -> str:
        return public_check.mask(text, MADE_UP_HASHES, len(MADE_UP_NAME))

    def test_masks_the_whole_of_overlapping_findings(self) -> None:
        cases = {
            joined("docs/alpha-bravo-charlie-jane", "@", "mail.invalid/x.md"): "docs/***/x.md",
            joined("fatal: path 'alpha-bravo-charlie.jane.doe", "@", "mail.invalid' is gone"): (
                "fatal: path '***' is gone"
            ),
            joined("write to jane.alpha-bravo-charlie.doe", "@", "mail.invalid end"): (
                "write to *** end"
            ),
            joined("docs/jos\u00e9.silva", "@", "mail.invalid/x.md"): "docs/***/x.md",
            joined("docs/\u00e9lise", "@", "mail.xn--p1ai/x.md"): "docs/***/x.md",
            joined("docs/jane", "@", "mail.invalid", "@", "other.invalid/x.md"): "docs/***/x.md",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.mask(text), expected)

    def test_masks_separate_findings_and_keeps_the_text_between(self) -> None:
        text = joined("alpha-bravo-charlie and jane", "@", "mail.invalid end")
        self.assertEqual(self.mask(text), "*** and *** end")


class EmailTest(unittest.TestCase):
    def test_finds_a_personal_address(self) -> None:
        for address in [
            joined("jane.doe", "@", "mail.invalid"),
            joined("someone", "@", "notexample.com"),
            joined("someone", "@", "example.com.invalid"),
            joined("other", "@", "github.com"),
            joined("x", "@", "noreply.github.com"),
            joined("jane", "@", "caf\u00e9.invalid"),
            joined("jane", "@", "\u00e9cole.mail.invalid"),
            joined("jane", "@", "mail.\u0440\u0444"),
            joined("jane", "@", "mail.xn--p1ai"),
            joined("jane", "@", "example.com.XN--P1AI"),
            joined("ren\u00e9", "@", "mail.invalid"),
            joined("jos\u00e9.silva", "@", "mail.invalid"),
            joined("\u00e9lise", "@", "mail.invalid"),
            joined("rene\u0301", "@", "mail.invalid"),
            joined("jane", "@", "cafe\u0301.invalid"),
            joined("ren\u00e9", "@", "example.com", "@", "mail.invalid"),
            joined("jane", "@", "example.com", "@", "mail.invalid"),
            # What joins a private domain to an allowed one, with no space.
            joined("jane", "@", "private.test\u6216www.example.com"),
            joined("jane", "@", "private.test_www.example.com"),
            joined("jane", "@", "x.invalid\u00e9.example.com"),
            joined("jane", "@", "private.test\u212a.example.com"),  # lower() makes this sign a k
            joined("jane", "@", "private.test_x.users.noreply.github.com"),
        ]:
            with self.subTest(address=address):
                self.assertEqual(rules("contact " + address + " today"), ["email-address"])

    def test_finds_an_address_that_a_digit_runs_into(self) -> None:
        for address in [
            joined("jane", "@", "mail.invalid2"),
            joined("jane", "@", "mail.invalid2026-12-25"),
        ]:
            with self.subTest(address=address):
                self.assertEqual(rules(address), ["email-address"])

    def test_allows_documentation_and_no_reply_addresses(self) -> None:
        for address in [
            joined("jane", "@", "example.com"),
            joined("jane", "@", "mail.example.org"),
            joined("jane", "@", "example.com2"),
            joined("jane", "@", "example.net"),
            joined("ren\u00e9", "@", "example.com"),
            joined("12345+someone", "@", "users.noreply.github.com"),
            joined("noreply", "@", "github.com"),
            joined("git", "@", "github.com"),
            joined("postgresql://app:pw", "@", "db.example.com/jobs"),
        ]:
            with self.subTest(address=address):
                self.assertEqual(rules("contact " + address), [])

    def test_ignores_shapes_that_are_not_addresses(self) -> None:
        for text in [
            "uses: actions/checkout@v7",
            "go run example/cmd/tool@v1.7.12",
            "@pytest.fixture",
            "a @ b.com",
            "uses: actions/caf\u00e9@v7",
            "@caf\u00e9.fixture",
            "\u00e9 @ b.com",
            "largeur_\u00e9@matrice.T",
            "package@1.2.3-xn--p1ai",
            "see mail.xn--p1ai",
            joined("jane", "@", "mail.xn--"),
            joined("jane", "@", "mail.invalid-"),
            joined("git clone git", "@", "github.com:someone/job-board.git"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(rules(text), [])

    def test_prints_the_first_letter_of_an_accented_name_and_domain(self) -> None:
        for address, redacted in {
            joined("ren\u00e9", "@", "mail.invalid"): "r***@m***",
            joined("\u00e9lise.d", "@", "\u00e9cole.invalid"): "\u00e9***@\u00e9***",
        }.items():
            with self.subTest(address=address):
                self.assertEqual([finding.redacted for finding in scan(address)], [redacted])

    def test_prints_only_a_redacted_form(self) -> None:
        findings = scan(joined("jane.doe", "@", "gmail.invalid"))
        printed = str(findings[0])
        self.assertIn("j***@g***", printed)
        self.assertNotIn("jane", printed)
        self.assertNotIn("gmail", printed)


class PhoneTest(unittest.TestCase):
    def test_finds_every_shape(self) -> None:
        for number in [
            joined("(212)", " 555-0234"),
            joined("212", "-555-0234"),
            joined("212", ".555.0234"),
            joined("+1 212", " 555 0234"),
            joined("+4479", "11123456"),
            joined("call 212", "-555-0234."),
            joined("212", "/555/0234"),
            joined("212", "/555-0234"),
            joined("(212)", "/555-0234"),
            joined("+1/212", "/555/0234"),
            joined("(212)", "-555-0234"),
            joined("(212)", ".555.0234"),
            joined("+1-(212)", "-555-0234"),
            joined("resume_212", "-555-0234.pdf"),
            joined("_212", "-555-0234_"),
            joined("jane_+4479", "11123456"),
        ]:
            with self.subTest(number=number):
                self.assertEqual(rules(number), ["phone-number"])

    def test_finds_typographic_spaces_and_dashes(self) -> None:
        for separator in "\u00a0\u2007\u2009\u202f\u2010\u2011\u2012\u2013\u2014\u2212\uff0d":
            number = separator.join(("212", "555", "0234"))
            with self.subTest(separator=ascii(separator)):
                self.assertEqual(rules(number), ["phone-number"])
                self.assertEqual(rules(f"+1{separator}{number}"), ["phone-number"])
                bracketed = separator.join(("(212)", "555", "0234"))
                self.assertEqual(rules(bracketed), ["phone-number"])

    def test_allows_the_fictional_range(self) -> None:
        for number in [
            joined("(212)", " 555-0100"),
            joined("212", "-555-0199"),
            joined("+1 212", " 555 0150"),
            joined("+1212", "5550142"),
            "212\u00a0555\u20110199",
            "212/555/0100",
            "(212)-555-0100",
            "_212-555-0100_",
        ]:
            with self.subTest(number=number):
                self.assertEqual(rules(number), [])

    def test_ignores_dates_versions_and_hashes(self) -> None:
        for text in [
            "released 2026-11-07 at 10:36",
            "version 212.555.0234.4",
            "address 10.212.555.0234",
            "commit 3a212-555-0234b",
            "p212-555-0234",
            "212-555-0234x12",
            joined("sha512-AbC+1234", "5678902344/xyz=="),
            "id 1212555023445678901",
            "+12345",
            "212-555-012",
            "sizes: 100-200-3000",
            joined("(112)", " 555-0234"),
            joined("212", "-155-0234"),
            "due 2026/12/25, or 12/25/2026",
            "https://jobs.example.com/2026/555/0234",
            "https://jobs.example.com/212/555/02345678",
            "about 200/300/40 of 250/300",
            "between 200\u2013300 and 2025\u20132026",
            "sizes 212\u2013555",
            "212\n555\n0234",
            "range(212)-555-0234",
            "total(212).555.0234",
            "width: Literal(212)-555-0234 = 1",
            "sizes[2](212)-555-02",
            "size = (212) - 555 - 1234",
            "size = (212)-555",
            "(212)-555-02345",
            "(212)\n555-0234",
        ]:
            with self.subTest(text=text):
                self.assertEqual(rules(text), [])

    def test_prints_only_the_last_two_digits(self) -> None:
        findings = scan(joined("212", "-555-0287"))
        printed = str(findings[0])
        self.assertIn("87", printed)
        self.assertNotIn("0287", printed)
        self.assertNotIn("212", printed)


def git_environment(home: str) -> dict[str, str]:
    """An environment in which git sees only the test's own repository.

    Inherited repository and identity variables would point git at the real
    checkout or stamp real identities; user and system configuration could add
    hooks or rewrite paths. All of it is cleared, and identities use example.com.
    """
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(
        {
            "HOME": home,
            "XDG_CONFIG_HOME": home,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "author@example.com",
            "GIT_COMMITTER_NAME": "Test Committer",
            "GIT_COMMITTER_EMAIL": "committer@example.com",
        }
    )
    return environment


class RepositoryTestCase(unittest.TestCase):
    """A throwaway git repository per test, removed afterwards."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="public-check-"))
        self.addCleanup(shutil.rmtree, self.folder)
        self.environment = git_environment(str(self.folder / "home"))
        self.repository = self.folder / "repository"
        self.repository.mkdir()
        self.git("init", "--quiet")

    def git(self, *arguments: str, environment: dict[str, str] | None = None) -> str:
        result = subprocess.run(
            ["git", *arguments],
            cwd=self.repository,
            env=environment or self.environment,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    def write(self, path: str, content: str | bytes) -> None:
        target = self.repository / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")

    def commit(self, message: str, **identity: str) -> None:
        """Record the index as a commit without running any hooks."""
        environment = dict(self.environment, **identity)
        tree = self.git("write-tree")
        parents = []
        if (
            subprocess.run(
                ["git", "rev-parse", "--verify", "--quiet", "HEAD"],
                cwd=self.repository,
                env=self.environment,
                capture_output=True,
            ).returncode
            == 0
        ):
            parents = ["-p", self.git("rev-parse", "HEAD")]
        commit = self.git("commit-tree", tree, *parents, "-m", message, environment=environment)
        self.git("update-ref", "HEAD", commit)

    def check(
        self, *arguments: str, stdin: str = "", folder: Path | None = None, **variables: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *arguments],
            cwd=folder or self.repository,
            env=dict(self.environment, **variables),
            input=stdin,
            capture_output=True,
            text=True,
        )

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def add_and_commit(self, path: str, content: str | bytes, message: str) -> str:
        self.write(path, content)
        self.git("add", path)
        self.commit(message)
        return self.head()

    def annotate(self, name: str, message: str, of: str = "HEAD", **identity: str) -> str:
        """Make an annotated tag, which is an object of its own, and give its name."""
        environment = dict(self.environment, **identity)
        self.git("tag", "--annotate", name, "--message", message, of, environment=environment)
        return self.git("rev-parse", f"refs/tags/{name}")


class StagedModeTest(RepositoryTestCase):
    def test_clean_staged_files_pass(self) -> None:
        self.write("notes.md", "write to someone@example.com\n")
        self.git("add", "notes.md")
        result = self.check("--staged")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("1 files, 0 commits, 0 refs, 0 findings, 0 skipped as binary", result.stdout)

    def test_reads_the_staged_content_not_the_working_tree(self) -> None:
        self.write("notes.md", joined("call 212", "-555-0234\n"))
        self.git("add", "notes.md")
        self.write("notes.md", "fixed in the working tree only\n")
        result = self.check("--staged")
        self.assertEqual(result.returncode, 1)
        self.assertIn("notes.md:1: phone-number: ***34", result.stdout)
        self.assertNotIn("0234", result.stdout)

    def test_checks_the_path_of_a_renamed_file(self) -> None:
        self.write("plain.md", "nothing here\n")
        self.git("add", "plain.md")
        self.commit("add a file")
        self.git("mv", "plain.md", joined("someone", "@", "mail.invalid.md"))
        result = self.check("--staged")
        self.assertEqual(result.returncode, 1)
        self.assertIn("*** (path): email-address: s***@m***", result.stdout)
        self.assertNotIn("someone", result.stdout)

    def test_skips_deleted_and_binary_files(self) -> None:
        self.write("gone.md", joined("call 212", "-555-0234\n"))
        self.git("add", "gone.md")
        self.commit("add a file")
        self.git("rm", "--quiet", "gone.md")
        self.write("image.bin", b"\x89PNG\x00" + joined("212", "-555-0234").encode())
        self.git("add", "image.bin")
        result = self.check("--staged")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("1 files, 0 commits, 0 refs, 0 findings, 1 skipped as binary", result.stdout)


    def test_reads_a_text_file_that_is_not_utf_8(self) -> None:
        for encoding, content, rule in [
            ("cp1252", joined("Jane\u2019s number is 212", "-555-0234"), "phone-number"),
            ("latin-1", joined("caf\xe9, write to jane", "@", "mail.invalid"), "email-address"),
            # What cannot be read stands inside the address or the number itself.
            ("latin-1", joined("ren\xe9", "@", "mail.invalid"), "email-address"),
            ("latin-1", joined("212", "\xa0555\xa00234"), "phone-number"),
        ]:
            with self.subTest(content=ascii(content)):
                self.write("list.csv", content.encode(encoding))
                self.git("add", "list.csv")
                result = self.check("--staged")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(f"list.csv:1: {rule}: ", result.stdout)
                self.assertIn("1 findings, 0 skipped as binary", result.stdout)

    def test_reads_where_a_file_turned_into_a_link_points(self) -> None:
        self.write("resume.md", "nothing here\n")
        self.git("add", "resume.md")
        self.commit("add a file")
        link = self.repository / "resume.md"
        link.unlink()
        link.symlink_to(joined("../resume 212", "-555-0234.pdf"))
        self.git("add", "resume.md")
        result = self.check("--staged")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("resume.md:1: phone-number: ***34", result.stdout)


class MessageModeTest(RepositoryTestCase):
    def test_finds_an_address_in_the_message(self) -> None:
        self.write("message.txt", joined("ask jane", "@", "mail.invalid\n"))
        result = self.check("--message-file", "message.txt")
        self.assertEqual(result.returncode, 1)
        self.assertIn("commit message:1: email-address: j***@m***", result.stdout)

    def message_with_a_cut(self, *below: str) -> str:
        """A message with a number in a comment, then the cut, then an address."""
        return "\n".join(
            [
                "add the health route",
                joined("# call 212", "-555-0234"),
                "# ------------------------ >8 ------------------------",
                *below,
                joined("+ contact jane", "@", "mail.invalid"),
                "",
            ]
        )

    def test_scans_comment_lines_and_ignores_the_diff_below_the_scissors(self) -> None:
        self.write("message.txt", self.message_with_a_cut(*CUT_NOTE))
        result = self.check("--message-file", "message.txt")
        self.assertEqual(result.returncode, 1)
        self.assertIn("commit message:2: phone-number: ***34", result.stdout)
        self.assertIn("1 findings", result.stdout)

    def test_ignores_the_diff_below_a_note_in_another_language(self) -> None:
        note = "# \u00c4ndern oder entfernen Sie nicht die obige Zeile."
        self.write("message.txt", self.message_with_a_cut(note).encode())
        result = self.check("--message-file", "message.txt")
        self.assertIn("commit message:2: phone-number: ***34", result.stdout)
        self.assertIn("1 findings", result.stdout)

    def test_scans_below_a_scissors_line_that_git_did_not_write(self) -> None:
        self.write("message.txt", self.message_with_a_cut())
        result = self.check("--message-file", "message.txt")
        self.assertEqual(result.returncode, 1)
        self.assertIn("commit message:4: email-address: j***@m***", result.stdout)
        self.assertIn("2 findings", result.stdout)

    def test_scans_the_whole_message_when_no_editor_was_opened(self) -> None:
        self.write("message.txt", self.message_with_a_cut(*CUT_NOTE))
        result = self.check("--message-file", "message.txt", GIT_EDITOR=":")
        self.assertEqual(result.returncode, 1)
        self.assertIn("commit message:6: email-address: j***@m***", result.stdout)
        self.assertIn("2 findings", result.stdout)

    def test_only_a_line_feed_starts_the_line_that_cuts_the_message(self) -> None:
        for separator in ("\r", "\f", "\v", "\u0085", "\u2028"):
            with self.subTest(separator=ascii(separator)):
                message = self.message_with_a_cut(*CUT_NOTE).replace("\n# ---", separator + "# ---")
                self.write("message.txt", message.encode())
                result = self.check("--message-file", "message.txt")
                self.assertIn("2 findings", result.stdout)


class TrackedModeTest(RepositoryTestCase):
    def test_checks_every_tracked_file_and_ignores_untracked_ones(self) -> None:
        self.write("clean.md", "nothing here\n")
        self.write("dirty/notes.md", joined("line one\nemail jane", "@", "mail.invalid\n"))
        self.write("untracked.md", joined("call 212", "-555-0234\n"))
        self.git("add", "clean.md", "dirty/notes.md")
        result = self.check("--tracked")
        self.assertEqual(result.returncode, 1)
        self.assertIn("dirty/notes.md:2: email-address: j***@m***", result.stdout)
        self.assertNotIn("untracked.md", result.stdout)
        self.assertIn("2 files, 0 commits, 0 refs, 1 findings, 0 skipped as binary", result.stdout)

    def test_works_from_a_subfolder(self) -> None:
        self.write("sub/clean.md", "nothing here\n")
        self.git("add", "sub/clean.md")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--tracked"],
            cwd=self.repository / "sub",
            env=self.environment,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 files, 0 commits, 0 refs, 0 findings", result.stdout)


class HistoryModeTest(RepositoryTestCase):
    def test_checks_messages_and_identities_of_every_commit(self) -> None:
        self.write("a.md", "a\n")
        self.git("add", "a.md")
        self.commit("first commit")
        self.write("b.md", "b\n")
        self.git("add", "b.md")
        self.commit(
            "second commit",
            GIT_AUTHOR_EMAIL=joined("jane", "@", "mail.invalid"),
        )
        self.commit(joined("third commit, call 212", "-555-0234"))
        result = self.check("--history")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(
            result.stdout, r"commit [0-9a-f]{12} author: email-address: j\*\*\*@m\*\*\*"
        )
        self.assertRegex(result.stdout, r"commit [0-9a-f]{12} message:1: phone-number: \*\*\*34")
        self.assertIn("2 files, 3 commits, 0 refs, 2 findings", result.stdout)

    def test_finds_a_file_added_in_one_commit_and_removed_in_the_next(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        self.add_and_commit("fixture.txt", joined("call 212", "-555-0234\n"), "add a fixture")
        self.add_and_commit("image.bin", b"\x00binary", "add an image")
        self.git("rm", "--quiet", "fixture.txt")
        self.commit("remove the fixture")
        result = self.check("--history")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(
            result.stdout, r"fixture\.txt \(blob [0-9a-f]{12}\):1: phone-number: \*\*\*34"
        )
        self.assertIn("3 files, 4 commits, 0 refs, 1 findings, 1 skipped as binary", result.stdout)

    def test_finds_a_path_that_no_longer_exists(self) -> None:
        self.add_and_commit(joined("ask-jane", "@", "mail.invalid.md"), "nothing\n", "add a file")
        self.git("mv", joined("ask-jane", "@", "mail.invalid.md"), "plain.md")
        self.commit("rename the file")
        result = self.check("--history")
        self.assertEqual(result.returncode, 1)
        self.assertIn("*** (path): email-address: a***@m***", result.stdout)
        self.assertNotIn("jane", result.stdout)

    def test_refuses_a_copy_that_holds_part_of_the_history(self) -> None:
        self.add_and_commit("a.md", "a\n", joined("call 212", "-555-0234"))
        self.add_and_commit("b.md", "b\n", "second commit")
        shallow = self.folder / "shallow"
        self.git("clone", "--quiet", "--depth=1", self.repository.as_uri(), str(shallow))
        result = self.check("--history", folder=shallow)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("git fetch --unshallow", result.stderr)

    def test_an_empty_repository_has_no_history(self) -> None:
        result = self.check("--history")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 files, 0 commits, 0 refs, 0 findings", result.stdout)


class PushModeTest(RepositoryTestCase):
    """What the pre-push hook passes: the remote's name, then one line per ref."""

    def push(self, *lines: str, remote: str = "origin") -> subprocess.CompletedProcess[str]:
        return self.check("--pushed", remote, stdin="".join(line + "\n" for line in lines))

    def test_checks_new_commits_with_their_files_and_identities(self) -> None:
        on_remote = self.add_and_commit("a.md", "a\n", "first commit")
        self.git("update-ref", "refs/remotes/origin/main", on_remote)
        self.add_and_commit("fixture.txt", joined("call 212", "-555-0234\n"), "add a fixture")
        self.git("rm", "--quiet", "fixture.txt")
        self.commit("remove the fixture", GIT_AUTHOR_EMAIL=joined("jane", "@", "mail.invalid"))
        result = self.push(f"refs/heads/main {self.head()} refs/heads/main {on_remote}")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"fixture\.txt \(blob [0-9a-f]{12}\):1: phone-number")
        self.assertRegex(result.stdout, r"commit [0-9a-f]{12} author: email-address: j\*\*\*@m")
        self.assertIn("1 files, 2 commits, 1 refs, 2 findings", result.stdout)

    def test_commits_the_remote_already_has_are_not_read_again(self) -> None:
        self.add_and_commit("a.md", "a\n", joined("call 212", "-555-0234"))
        self.git("update-ref", "refs/remotes/origin/main", self.head())
        self.add_and_commit("b.md", "b\n", "second commit")
        result = self.push(f"refs/heads/main {self.head()} refs/heads/main {NO_COMMIT}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 files, 1 commits, 1 refs, 0 findings", result.stdout)

    def test_the_remote_commit_bounds_a_remote_with_no_tracking_refs(self) -> None:
        known = self.add_and_commit("a.md", "a\n", joined("call 212", "-555-0234"))
        self.add_and_commit("b.md", "b\n", "second commit")
        result = self.push(
            f"refs/heads/main {self.head()} refs/heads/main {known}", remote="elsewhere"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 files, 1 commits, 1 refs, 0 findings", result.stdout)

    def test_an_unknown_remote_commit_reads_everything_new(self) -> None:
        self.add_and_commit("a.md", "a\n", joined("call 212", "-555-0234"))
        unknown = "1" * 40
        result = self.push(f"refs/heads/main {self.head()} refs/heads/main {unknown}")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("1 files, 1 commits, 1 refs, 1 findings", result.stdout)

    def test_checks_the_remote_ref_name(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        ref = joined("refs/heads/ask-jane", "@", "mail.invalid")
        result = self.push(f"refs/heads/main {self.head()} {ref} {NO_COMMIT}")
        self.assertEqual(result.returncode, 1)
        self.assertIn("refs/heads/*** (ref): email-address: a***@m***", result.stdout)
        self.assertNotIn("jane", result.stdout)

    def test_a_deletion_sends_nothing_to_check(self) -> None:
        self.add_and_commit("a.md", "a\n", joined("call 212", "-555-0234"))
        result = self.push(f"(delete) {NO_COMMIT} refs/heads/old {self.head()}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 files, 0 commits, 0 refs, 0 findings", result.stdout)

    def test_checks_an_annotated_tag_of_a_commit_the_remote_has(self) -> None:
        self.git("update-ref", "refs/remotes/origin/main", self.add_and_commit("a.md", "a\n", "a"))
        clean = self.annotate("v1", "first release")
        result = self.push(f"refs/tags/v1 {clean} refs/tags/v1 {NO_COMMIT}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        told = self.annotate("v2", joined("call 212", "-555-0234"))
        result = self.push(f"refs/tags/v2 {told} refs/tags/v2 {NO_COMMIT}")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"tag {told[:12]} message:1: phone-number: ***34", result.stdout)
        self.assertIn("0 files, 0 commits, 1 refs, 1 findings", result.stdout)

    def test_checks_the_name_a_tag_was_made_under_when_pushed_as_another(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        tag = self.annotate(joined("ask-jane", "@", "mail.invalid"), "first release")
        result = self.push(f"{tag} {tag} refs/tags/v1 {NO_COMMIT}")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"tag {tag[:12]} name: email-address: a***@m***", result.stdout)
        self.assertNotIn("jane", result.stdout)

    def test_a_name_holding_an_unusual_separator_is_still_one_name(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        for separator in ("\u2028", "\u0085", "\u00a0"):
            with self.subTest(separator=ascii(separator)):
                name = f"refs/heads/one{separator}two"
                result = self.push(f"{name} {self.head()} {name} {NO_COMMIT}")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("1 files, 1 commits, 1 refs, 0 findings", result.stdout)

    def test_a_commit_named_with_a_space_in_it_is_still_one_field(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        result = self.push(f"HEAD^{{/first commit}} {self.head()} refs/heads/main {NO_COMMIT}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 files, 1 commits, 1 refs, 0 findings", result.stdout)

    def test_a_malformed_line_is_a_usage_error(self) -> None:
        self.assertEqual(self.push("refs/heads/main only-two").returncode, 2)


class RefsModeTest(RepositoryTestCase):
    def test_checks_every_branch_and_tag_name(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        self.git("branch", "clean-branch")
        self.git("update-ref", joined("refs/tags/ask-jane", "@", "mail.invalid"), "HEAD")
        result = self.check("--refs")
        self.assertEqual(result.returncode, 1)
        self.assertIn("refs/tags/*** (ref): email-address: a***@m***", result.stdout)
        self.assertNotIn("jane", result.stdout)
        self.assertIn("0 files, 0 commits, 3 refs, 1 findings", result.stdout)

    def test_checks_the_tagger_and_message_of_every_annotated_tag(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        self.git("tag", "plain")
        self.annotate("v1", "first release")
        told = self.annotate("v2", "second release\n\n" + joined("call 212", "-555-0234"))
        address = joined("jane", "@", "mail.invalid")
        signed = self.annotate("v3", "third release", GIT_COMMITTER_EMAIL=address)
        result = self.check("--refs")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"tag {told[:12]} message:3: phone-number: ***34", result.stdout)
        self.assertIn(f"tag {signed[:12]} tagger: email-address: j***@m***", result.stdout)
        self.assertNotIn("jane", result.stdout)
        self.assertIn("0 files, 0 commits, 5 refs, 2 findings", result.stdout)

    def test_checks_a_tag_that_only_another_tag_points_at(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        inner = self.annotate("inner", joined("call 212", "-555-0234"))
        self.annotate("outer", "a tag of a tag", of="inner")
        self.git("update-ref", "-d", "refs/tags/inner")
        result = self.check("--refs")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"tag {inner[:12]} message:1: phone-number: ***34", result.stdout)

    def test_a_name_holding_a_line_separator_is_still_one_name(self) -> None:
        self.add_and_commit("a.md", "a\n", "first commit")
        for separator in ("\u2028", "\u2029", "\u0085"):
            self.git("update-ref", f"refs/heads/one{separator}two", "HEAD")
        result = self.check("--refs")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 files, 0 commits, 4 refs, 0 findings", result.stdout)


class UsageTest(RepositoryTestCase):
    def test_a_mode_is_required(self) -> None:
        self.assertEqual(self.check().returncode, 2)

    def test_modes_are_exclusive(self) -> None:
        self.assertEqual(self.check("--tracked", "--history").returncode, 2)

    def test_a_missing_message_file_is_a_usage_error(self) -> None:
        self.assertEqual(self.check("--message-file", "absent.txt").returncode, 2)

    def test_outside_a_repository_is_a_usage_error(self) -> None:
        outside = self.folder / "outside"
        outside.mkdir()
        environment = dict(self.environment, GIT_CEILING_DIRECTORIES=str(self.folder))
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--tracked"],
            cwd=outside,
            env=environment,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_a_git_error_never_repeats_a_finding(self) -> None:
        address = joined("jane", "@", "mail.invalid")
        environment = mock.patch.dict(os.environ, self.environment, clear=True)
        with environment, self.assertRaises(public_check.UsageError) as raised:
            public_check._git(self.repository, "show", ":" + address)
        self.assertIn("***", str(raised.exception))
        self.assertNotIn("jane", str(raised.exception))


class HooksTest(RepositoryTestCase):
    """The tracked hooks, run directly against a copy of the check."""

    def setUp(self) -> None:
        super().setUp()
        shutil.copytree(REPOSITORY / ".githooks", self.repository / ".githooks")
        (self.repository / "tools").mkdir()
        shutil.copy2(SCRIPT, self.repository / "tools" / "public_check.py")

    def hook(self, name: str, *arguments: str, stdin: str = "") -> int:
        return subprocess.run(
            [str(self.repository / ".githooks" / name), *arguments],
            cwd=self.repository,
            env=self.environment,
            input=stdin,
            capture_output=True,
            text=True,
        ).returncode

    def test_pre_commit_judges_the_staged_files(self) -> None:
        self.write("notes.md", "nothing here\n")
        self.git("add", "notes.md")
        self.assertEqual(self.hook("pre-commit"), 0)
        self.write("notes.md", joined("call 212", "-555-0234\n"))
        self.git("add", "notes.md")
        self.assertEqual(self.hook("pre-commit"), 1)

    def test_commit_msg_judges_the_message(self) -> None:
        self.write("clean.txt", "add the health route\n")
        self.write("dirty.txt", joined("ask jane", "@", "mail.invalid\n"))
        self.assertEqual(self.hook("commit-msg", "clean.txt"), 0)
        self.assertEqual(self.hook("commit-msg", "dirty.txt"), 1)

    def test_pre_push_judges_what_is_pushed(self) -> None:
        self.add_and_commit("notes.md", "nothing here\n", "first commit")
        line = f"refs/heads/main {self.head()} refs/heads/main {NO_COMMIT}\n"
        self.assertEqual(self.hook("pre-push", "origin", "unused-url", stdin=line), 0)
        self.add_and_commit("notes.md", joined("call 212", "-555-0234\n"), "second commit")
        line = f"refs/heads/main {self.head()} refs/heads/main {NO_COMMIT}\n"
        self.assertEqual(self.hook("pre-push", "origin", "unused-url", stdin=line), 1)

    def test_hooks_are_executable_in_git(self) -> None:
        listing = subprocess.run(
            ["git", "ls-files", "--stage", ".githooks"],
            cwd=REPOSITORY,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        modes = {line.split()[-1]: line.split()[0] for line in listing.splitlines()}
        self.assertEqual(
            modes,
            {
                ".githooks/commit-msg": "100755",
                ".githooks/pre-commit": "100755",
                ".githooks/pre-push": "100755",
            },
        )


if __name__ == "__main__":
    unittest.main()
