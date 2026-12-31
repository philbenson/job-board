#!/usr/bin/env python3
"""Hold the samples on the repository's pages to the code that they name.

A sample is a block between two lines of ``` on a tracked page (`*.md`). In each one,
and in each command inside a line of text, every name that this repository makes is
looked for in the files that make it. A name that is gone fails. So does a sample in
which nothing was looked for, unless a mark right above it says why:

    <!-- not checked: every name in it is Amazon's -->

A command is looked up from the folder that it starts in, and from no other. The page
says which in words above: "from `backend/`", "from this folder", "from the repository
root", or "in the same terminal", which is where the sample before it ended. The nearest
of these counts, in the same section or in one that holds it.

No sample is run, so this cannot notice a command that fails, or steps in the wrong order.
Nor does it look at the text around a sample, a sample that is only indented, or:
- an option of another program, or a name that AWS, GitHub or another company makes;
- a program that is not in PROGRAMS, below, with all that is given to it;
- the value of most options, or an option that stands alone in a line of text;
- the words that a log is searched for, a value in a printed line, or an image's version;
- where a name is found: only in a comment, or as the name of another thing, will do.

It exits with 0 when nothing failed, 1 when something did, and 2 when it could not run.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shlex
import subprocess
import sys
import textwrap
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from fnmatch import fnmatch
from itertools import takewhile
from pathlib import Path

# What a page is read into. A mark that is code in a line of text shows what one looks like.
PIECE = re.compile(
    r"""
    (?:^[ ]*(?P<mark><!--\s*not\ checked:\s*(?:(?!-->|`{3}|~{3}).)+(?<=\S)\s*-->)\s*)?
        ^(?P<indent>[ ]*)(?P<edge>`{3,}|~{3,})(?P<label>[\w-]*)[ ]*\n
        (?P<body>.*?)^(?P=indent)(?P<end>(?P=edge))[ ]*$
    | (?<!`)`(?P<code>[^`\n]+)`(?!`)
    | (?P<stray><!--\s*not\ checked\b.*?-->)
    | ^(?P<heading>\#{1,6})[ ]
    | \bfrom\s+(?:`(?P<folder>[\w./-]+/)`|(?P<here>this\ folder)|the\ repository\b)
    | (?P<same>\bin\ the\ same\ terminal\b)
    """,
    re.VERBOSE | re.MULTILINE | re.DOTALL | re.IGNORECASE,
)
# Any line that a reader could take for the edge of a sample, also in a list or a quotation.
EDGE = re.compile(r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t>]+)*(`{3}|~{3}).*$", re.MULTILINE)
A_PATH = re.compile(
    r"[\w.-]+(?:/[\w.-]*)+|[\w.-]*\.(?:hcl|py|sh|tf|toml|ya?ml)|(?:\w+\.)?Dockerfile"
)
A_FILE_TO_COPY = re.compile(r"(?![-/])[\w./-]+")  # with any name, but inside the repository
UNKNOWN = "\N{HORIZONTAL ELLIPSIS}"  # stands for a placeholder, such as <board>
# Settings that another program reads, not this repository's code.
THEIRS = {"AWS_REGION", "CGO_ENABLED", "GIT_DIR", "GOARCH", "GOOS", "SSL_CERT_FILE"}
OF_A_SAMPLE = {"OLD_DATABASE_URL"}  # what a sample sets for its own later lines
WRITES = {"-o", ">", ">>", "2>", "<<"}  # before what a command makes, or writes
# The options of uv that take a value, those that a page is likely to give.
WITH_A_VALUE = {"--env-file", "--extra", "--group", "--package", "--project", "--python", "--with"}
# The options of Docker's compose that take no value, those that a page is likely to give.
SWITCHES = {"-d", "--wait", "--rm", "-T", "-i", "-t", "-it", "--build"}
SOURCE = "backend/src/"
MODELS, CODES = (f"{SOURCE}job_board/{name}.py" for name in ("models", "table_codes"))
WORKFLOWS = ".github/workflows/"


class Stopped(Exception):
    """The check cannot run, or cannot look up the rest of a sample."""


def run_git(*arguments: str) -> str:
    result = subprocess.run(["git", *arguments], capture_output=True, text=True)
    if result.returncode:
        raise Stopped(result.stderr.strip())
    return result.stdout


@functools.cache
def tracked() -> dict[str, None]:
    """Every tracked file, and every folder that holds one."""
    files = [path for path in run_git("ls-files", "-z").split("\0") if os.path.isfile(path)]
    return dict.fromkeys(files + [str(folder) for path in files for folder in Path(path).parents])


@functools.cache
def text_of(*patterns: str) -> str:
    """The files that match, one after another. A star stands for slashes too."""
    files = [Path(path) for path in tracked() if any(fnmatch(path, each) for each in patterns)]
    text = "\n".join(file.read_text(encoding="utf-8", errors="replace") for file in files)
    return text.replace("${local.name}", "job-board")  # as Terraform puts it into its names


def after(option: str, words: Sequence[str]) -> str:
    return words[words.index(option) + 1] if option in words[:-1] else ""


@dataclass
class Reader:
    """Looks up the names of one sample, or of one command in a line of text."""

    folder: str | None  # None while the page has not said it
    cloned: str = ""
    looked_up: int = 0
    failures: list[tuple[str, str]] = field(default_factory=list)

    def hold(self, found: object, name: str, where: str, needed: bool = False) -> None:
        """The rest of the sample is not read when it needs a name that is not found."""
        if UNKNOWN not in name:
            self.looked_up += 1
            if found:
                return
            self.failures.append((name, f"not found in {where}"))
        if needed:
            raise Stopped

    def stop(self, name: str, why: str) -> None:
        self.looked_up += 1
        self.failures.append((name, why))
        raise Stopped

    def path(self, *parts: str) -> str:
        """The file or folder that a path leads to from the folder of the command."""
        name = os.path.join(*parts)
        if self.folder is None and UNKNOWN not in name:
            self.stop(name, "the page does not say in words above which folder it starts in")
        path = os.path.normpath(os.path.join(self.folder or "", name))
        self.hold(path in tracked(), name, f"the repository, from {self.folder}/", needed=True)
        return path

    def module(self, name: str, of_package: str = "__init__.py") -> str:
        """The text of a module of the backend, or of every file of a package."""
        path = SOURCE + name.replace(".", "/")
        found = f"{path}.py" in tracked() or f"{path}/{of_package}" in tracked()
        self.hold(found, name, SOURCE, needed=True)
        return text_of(f"{path}.py", f"{path}/*.py")

    def shell(self, text: str) -> None:
        # Of what a terminal shows, only the commands: "$ " stands before each.
        text = "\n".join(re.findall(r"(?m)^\$ ((?:.*\\\n)*.*)", text)) or text
        text = re.sub(r"<\w[^<>\n]*>", UNKNOWN, text)
        text = re.sub(r"(?m)(?<!\S)#\s.*$", "", text).replace("\\\n", " ")  # without comments
        text = re.sub(  # the lines of a file written in the terminal become one word
            r"(?ms)<<\s*(['\"]?)(\w+)\1(.*?)\n(.*?)^\2$",
            lambda file: f"<< {shlex.quote(file[4])}{file[3]}",
            text,
        )
        text = re.sub(  # a loop becomes its commands, once for each value
            r"(?s)\bfor (\w+) in ([^;\n]*);\s*do\b(.*?)\bdone\b",
            lambda loop: "\n".join(loop[3].replace(f"${loop[1]}", n) for n in loop[2].split()),
            text,
        )
        # A command inside another is read when the outer one is, so from the same folder.
        inner: list[str] = []
        while match := re.search(r"\$\(([^()]*)\)", text):
            text = f"{text[: match.start()]}«{len(inner)}»{text[match.end() :]}"
            inner.append(match[1])
        self.commands(text, inner)

    def commands(self, text: str, inner: Sequence[str]) -> None:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()\n")
        lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t", True, ""
        command: list[str] = []
        outside: list[str | None] = []  # the folders that open brackets go back to
        try:
            words = [*lexer, ";"]
        except ValueError:  # a quotation mark with no other
            self.stop(text.strip().split("\n")[0], "cannot be read as shell")
        for word in words:
            if word.strip(";&|()\n"):
                self.any_word(word)
                # An option and its value are two words, however they are joined.
                command += word.split("=", 1) if word.startswith("-") else [word]
                continue
            for number in re.findall(r"«(\d+)»", " ".join(command)):
                self.commands(f"({inner[int(number)]})", inner)
            self.command(command)
            command = []
            for bracket in re.findall(r"[()]", word):
                if bracket == "(":
                    outside.append(self.folder)
                elif outside:
                    self.folder = outside.pop()

    def command(self, words: Sequence[str]) -> None:
        settings = list(takewhile(lambda word: re.match(r"\w+=", word), words))
        words = words[len(settings) :]
        if words:  # with no command after it, NAME=value is a variable of the shell
            for word in [*settings, *(words[1:] if words[0] == "export" else ())]:
                self.setting(word.split("=")[0])
            if words[0] in PROGRAMS and words[1:]:
                PROGRAMS[words[0]](self, words[1:])

    def any_word(self, word: str) -> None:
        """A name in a module, or a query."""
        for module, name in re.findall(r"\b(job_board\.[\w.]+)(?::| import )(\w+)", word):
            made = rf"(?m)^(?:(?:async )?def|class) {name}\b|^{name}\b[^=\n]*="
            self.hold(re.search(made, self.module(module)), name, module)
        for query in re.findall(r'(?:^|")((?:SELECT|WITH|INSERT|DELETE|UPDATE)\s[^"]*)', word):
            self.sql(query)

    def sql(self, query: str) -> None:
        # Such as a code that a column holds, but not a word given to a function.
        for value in re.findall(r"(?<!\w\()'([a-z_]+)'", query):
            found = re.search(rf"['\"]{value}['\"]", text_of(MODELS, CODES))
            self.hold(found, value, f"{MODELS} or {CODES}")
        query = re.sub(r"'[^']*'", "", query)
        made_here = set(re.findall(r"\w+(?= AS \()|(?<=\bAS )\w+", query))
        made_here |= set(re.findall(r"\b(?:FROM|INTO|JOIN|UPDATE)\s+\w+\s+([a-z]\w*)", query))
        tables = set(re.findall(r"\b(?:FROM|INTO|JOIN|UPDATE)\s+(\w+)", query)) - made_here
        kept = dict(re.findall(r'(?ms)__tablename__ = "(\w+)"(.*?)(?=^class |\Z)', text_of(MODELS)))
        columns = {"false", "true"}
        for table in sorted(tables):
            self.hold(table in kept, table, f"the tables of {MODELS}", needed=True)
            columns |= set(re.findall(r"(?m)^    (\w+): Mapped", kept[table]))
        words = set(re.findall(r"\b[a-z_]+\b(?!\s*\()", query))  # a bracket follows a function
        for name in sorted(words - made_here - tables):
            self.hold(name in columns, name, f"the columns of {', '.join(sorted(tables))}")

    def setting(self, name: str) -> None:
        """A setting is quoted in the code, or is a field of the backend's settings."""
        if name in THEIRS | OF_A_SAMPLE:
            return
        part = self.path(".").split("/")[0]
        code = text_of(f"{part}/*.py", f"{part}/*.go")
        found = re.search(rf'"{name}"|(?m:^    {name.lower()}: )', code)
        way_out = "if another program reads it, add it to THEIRS in tools/samples_check.py"
        self.hold(found, name, f"the settings that the code of {part}/ reads: {way_out}")

    def cat(self, words: Sequence[str]) -> None:
        """A file, or the lines of one that a sample writes: settings, or Terraform's variables."""
        self.paths(words)
        for name in re.findall(r"(?m)^(\w+)\s*=", after("<<", words)):
            if after(">", words).endswith(".tfvars"):
                self.terraform(["-var", name])
            else:
                self.setting(name)

    def cd(self, words: Sequence[str]) -> None:
        self.folder = "." if words[0] == self.cloned else self.path(words[0])

    def paths(self, words: Sequence[str], a_path: re.Pattern[str] = A_PATH) -> None:
        given = [word for at, word in enumerate(words) if not at or words[at - 1] not in WRITES]
        for word in given:  # one test of a file is told by ::, and all of Go under a folder by /...
            word = re.sub(r"^\$PWD/|/\.\.\.$|::.*", "", word)
            if a_path.fullmatch(word):
                self.path(word)

    def cp(self, words: Sequence[str]) -> None:
        self.paths(words[:-1], A_FILE_TO_COPY)  # the last one is where it goes

    def aws(self, words: Sequence[str]) -> None:
        for name in re.findall(r"job-board-[\w-]*|/job-board/[\w-]*", " ".join(words)):
            ends = "" if name.endswith(("-", "/")) else r"(?![\w-])"
            found = re.search(re.escape(name) + ends, text_of("infra/*.tf"))
            self.hold(found, name, "the names of infra/")
        self.paths(words)

    def uvx(self, words: Sequence[str]) -> None:
        """A program at a version, which is the one that the workflows run."""
        for word in words:
            if re.fullmatch(r"[\w./-]+(?:@|==)v?\d[\w.]*", word):
                used = re.search(re.escape(word) + r"(?![\w.])", text_of(f"{WORKFLOWS}*"))
                self.hold(used, word, WORKFLOWS)
        self.paths(words)

    def go(self, words: Sequence[str]) -> None:
        (self.uvx if words[0] == "run" else self.paths)(words)

    def python(self, words: Sequence[str]) -> None:
        """An option or a word after a module or a script of ours is quoted in its code."""
        name = after("-m", words) or "".join(words[:1])
        if name.startswith("job_board"):
            code = self.module(name, "__main__.py")
        elif name.endswith(".py"):
            code = text_of(self.path(name))
        else:
            self.paths(words)
            return
        words = words[words.index(name) :]
        for at, word in enumerate(words[1:]):
            a_value = words[at].startswith("-") or words[at] in WRITES
            if re.fullmatch(r"--[a-z-]+" if a_value else r"--[a-z-]+|[a-z]+", word):
                self.hold(f'"{word}"' in code, word, f"the code of {name}")

    def uv(self, words: Sequence[str]) -> None:
        if words[:1] in (["run"], ["sync"]):
            lock = self.path(after("--project", words), "uv.lock")
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2 if words[0] in WITH_A_VALUE else 1 :]
            program = "".join(words[:1])
            package = after("-m", words) if program == "python" else program
            if package and not package.startswith("job_board"):
                self.hold(f'name = "{package}"' in text_of(lock), package, lock)
            PROGRAMS.get(program, Reader.paths)(self, words[1:])

    def npm(self, words: Sequence[str]) -> None:
        if words[:1] == ["ci"]:
            self.path(after("--prefix", words), "package-lock.json")
        elif words[:1] in (["run"], ["test"]):
            package = self.path(after("--prefix", words), "package.json")
            script = after("run", words) or "test"
            scripts = json.loads(text_of(package)).get("scripts", {})
            self.hold(script in scripts, script, f"the scripts of {package}")

    def docker(self, words: Sequence[str]) -> None:
        if words[0] == "compose":
            named: list[str] = []  # what is no option, nor the value of one: "up", then a service
            for at, word in enumerate(words[1:]):
                before = words[at]
                switch = before in SWITCHES or (before == "-f" and "logs" in named)
                if not word.startswith("-") and (switch or not before.startswith("-")):
                    named.append(word)
            if named[1:] and re.fullmatch(r"[a-z][\w-]*", named[1]):
                services = re.findall(r"(?m)^  ([\w-]+):", text_of(self.path("compose.yaml")))
                self.hold(named[1] in services, named[1], "the services of compose.yaml")
        elif "build" in words:
            file = self.path(after("-f", words) or "Dockerfile")
            name = after("--build-arg", words).split("=")[0]
            if name:
                found = re.search(rf"(?m)^ARG {name}\b", text_of(file))
                self.hold(found, name, f"the arguments of {file}")

    def gh(self, words: Sequence[str]) -> None:
        if words[:2] == ["workflow", "run"] and words[2:]:
            self.hold(WORKFLOWS + words[2] in tracked(), words[2], WORKFLOWS)

    def git(self, words: Sequence[str]) -> None:
        if words[:1] == ["clone"]:
            self.cloned = os.path.basename(words[-1]).replace(".git", "")
        if "--" in words:
            self.paths(words[words.index("--") + 1 :])

    def terraform(self, words: Sequence[str]) -> None:
        line, chdir = " ".join(words), after("-chdir", words)
        blocks = {name: f'output "{name}"' for name in re.findall(r"-raw (\w+)", line)}
        blocks.update((name, f'variable "{name}"') for name in re.findall(r"-var (\w+)", line))
        for kind, name in re.findall(r"\b(aws_\w+)\.(\w+)", line):
            blocks[f"{kind}.{name}"] = f'resource "{kind}" "{name}"'
        if blocks or (chdir and UNKNOWN not in chdir):
            folder = os.path.dirname(self.path(chdir or ".", "versions.tf"))  # in every root
            for name, block in blocks.items():
                self.hold(block in text_of(f"{folder}/*.tf"), name, f"the Terraform of {folder}/")

    def printed(self, text: str) -> None:
        """A log line of the fetcher, or the counts that a module of the backend prints."""
        code = [path for path in tracked() if re.search(r"(?<!_test)\.go$", path)]
        for message, fields in re.findall(r'msg="([^"]*)"(.*)', text):
            source = next((path for path in code if f'"{message}"' in text_of(path)), "")
            self.hold(source, message, "the messages of fetcher/")
            for name in re.findall(r"(\w+)=", fields) if source else ():
                self.hold(f'"{name}"' in text_of(source), name, source)
        for module, said in re.findall(r"(job_board[\w.]+): (.*)", text):
            for name in re.findall(r"\d+ ([a-z ]+)", said):  # as in "25 rated"
                self.hold(re.search(rf"(?:%d|\}}) {name}\b", self.module(module)), name, module)

    def drawing(self, text: str) -> None:
        for name in re.findall(r"(?<![\w/])[\w.-]+/(?![\w/])", text):
            self.hold(name[:-1] in tracked(), name, "the folders of the repository")


SAMPLES = {"sql": Reader.sql, "text": Reader.printed}  # and with no label, a drawing
SAMPLES.update(dict.fromkeys(["sh", "bash", "shell", "console"], Reader.shell))
READ_BY_NAME = ["aws", "cat", "cd", "cp", "docker", "gh", "git", "go", "npm", "python"]
READ_BY_NAME += ["terraform", "uv", "uvx"]
ONLY_PATHS = ["export", "grep", "sh", "tflint", "uvicorn"]
PROGRAMS = {name: getattr(Reader, name) for name in READ_BY_NAME}
PROGRAMS.update(dict.fromkeys(ONLY_PATHS, Reader.paths), mv=Reader.cp, python3=Reader.python)


def check_page(page: str, tally: Counter[str]) -> list[str]:
    """The failures of a page, by line."""
    text = Path(page).read_text(encoding="utf-8", errors="replace")
    failures: list[tuple[int, str, str]] = []  # where on the page, the name, and why
    sections: list[tuple[int, str | None]] = [(0, None)]  # the folder that each open one says
    ended: str | None = None  # where the last sample left its terminal

    def look_up(piece: re.Match[str], group: str, look: Callable[[Reader, str], None]) -> Reader:
        reader = Reader(next((said for _, said in reversed(sections) if said), None))
        with suppress(Stopped):
            look(reader, textwrap.dedent(piece[group]))
        for name, why in reader.failures:
            # A name that a loop puts together is told at its sample's first line.
            position = piece.start(group) + max(piece[group].find(name), 0)
            failures.append((position, name, why))
        return reader

    for piece in PIECE.finditer(text):
        mark = piece["mark"]
        if piece["edge"]:
            look = SAMPLES.get(piece["label"], Reader.drawing)
            reader = look_up(piece, "body", look)
            ended = reader.folder if look is Reader.shell else ended
            tally["held" if reader.looked_up else "marked" if mark else "bare"] += 1
            if mark and reader.looked_up:
                failures.append((piece.start(), mark, "the sample below is checked: take it out"))
            elif not mark and not reader.looked_up:
                why = "no name in this sample was looked up: write <!-- not checked: why --> above"
                why += ", or teach tools/samples_check.py the command"
                failures.append((piece.start(), piece["body"].strip().split("\n")[0], why))
        elif piece["code"]:
            program = re.match(r"(?:\w+=\S*\s+)*(\S*)", piece["code"])
            if program and program[1] in PROGRAMS:
                tally["commands"] += bool(look_up(piece, "code", Reader.shell).looked_up)
        elif piece["stray"]:
            failures.append((piece.start(), piece["stray"], "needs a reason and a sample below it"))
        elif piece["heading"]:
            level = len(piece["heading"])
            sections = [each for each in sections if each[0] < level] + [(level, None)]
        else:
            folder = piece["folder"] or (os.path.dirname(page) if piece["here"] else "")
            said = ended if piece["same"] else os.path.normpath(folder)
            sections[-1] = (sections[-1][0], said)
            if said and said not in tracked():
                failures.append((piece.start(), folder, "not found in the repository"))
    edges = {piece.start(group) for piece in PIECE.finditer(text) for group in ("edge", "end")}
    others = [edge for edge in EDGE.finditer(text) if edge.start(1) not in edges]
    failures += [(edge.start(), edge[0], "not read as the edge of a sample") for edge in others]
    return [
        f"{page}:{text.count(chr(10), 0, position) + 1}: {' '.join(name.split())}: {why}"
        for position, name, why in sorted(failures)
    ]


def main(argv: Sequence[str]) -> int:
    tally: Counter[str] = Counter()
    try:
        if argv:
            raise Stopped("it takes no arguments")
        os.chdir(run_git("rev-parse", "--show-toplevel").rstrip("\n"))
        pages = [path for path in tracked() if path.endswith(".md")]
        if not pages:
            raise Stopped("no page (*.md) is tracked here")
    except Stopped as error:
        print(f"samples check: {error}", file=sys.stderr)
        return 2
    failures = [failure for page in pages for failure in check_page(page, tally)]
    print(
        *failures,
        f"samples check: {tally['held']} samples held, {tally['marked']} marked, "
        f"{tally['commands']} commands in lines of text held, {len(failures)} failures",
        sep="\n",
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
