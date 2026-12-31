"""Whatever reads a person's or a posting's text answers soon, however one thing repeats in it.

A pattern can take the square of a text's length, or worse, where one character stands many times in
a row, and some of these texts are read while the service answers nobody else. So each row of
``ROWS`` is a function that the service gives such a text, with the longest that it is given. One
test repeats one thing after another to that length, and holds each reading to ``SECONDS``. The
other names every function with a pattern or a ``while`` that no row reaches, so whoever adds one is
told of it.

Five things get past both:

- A function that reads by ``for``, or by a generator, alone is never named, as ``composed`` in
  ``text/short_text.py`` is not.
- A pattern split under a name in small letters, or a method of one that is kept under another
  name, is never named.
- The square of a short text is quick. Only the rows of 60,000 characters or more are sure to show
  a pattern that is tried anew from each character.
- A row that reaches a function may still not read its slow part, since a function can return
  before it.
- Only one thing is repeated at a time. A pattern may be slow for two that alternate, or for a run
  that stands after one opening. The tests beside such a pattern plant that.
"""

import ast
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from types import CodeType

import pytest
from pydantic import ValidationError
from pydantic_core import PydanticCustomError

import job_board
from job_board.briefs.copied_words import OwnWords
from job_board.briefs.draft import MAX_LINE_LENGTH
from job_board.interview.answer_text import checked_answer
from job_board.job_notes.document import MAX_DOCUMENT_LENGTH
from job_board.job_notes.note import MAX_NOTE_LENGTH
from job_board.job_search.places import (
    LONGEST_FOR_THE_RANK,
    found_for,
    offers,
    would_move_for,
)
from job_board.leads.search_request import MAX_PLACE_LENGTH
from job_board.links.addresses import BY_HOST, LONGEST_ADDRESS, AddressRefused, read_address
from job_board.postings.head import PostingHead
from job_board.postings.own import MAX_DESCRIPTION_LENGTH, JobToAdd
from job_board.postings.posting_text import plain_text
from job_board.profiles.sections import MAX_RULE_LENGTH, MAX_TITLE_LENGTH, Places
from job_board.questions.answer import answer_parts
from job_board.questions.limits import MAX_TEXT_READ
from job_board.questions.model import MAX_TOKENS
from job_board.questions.prompt import found_block
from job_board.resumes.text_rules import MAX_RESUME_TEXT_LENGTH, checked_resume_text, cleaned
from job_board.tailoring.added_facts import Source, added_fact
from job_board.tailoring.draft import MOST_SOURCES
from job_board.tailoring.languages import is_in_english
from job_board.tailoring.own_lines import LONGEST_LINE, LONGEST_SENTENCE, own_lines, whole_sentences
from job_board.tailoring.tailored_resume import LONGEST_TAILORED_LINE
from job_board.text.addresses_left_out import given_words
from job_board.text.long_text import checked_writing
from job_board.text.short_text import checked_text
from job_board.title_filters.wanted_titles import wanted_titles
from job_board.titles.levels import junior_in, training_in
from job_board.titles.reading import words
from job_board.titles.title_spelling import without_levels

# The slowest reading, which grows only with the length, takes half a second on a quiet laptop. A
# slower computer takes up to four times as long, and this leaves room beyond that.
SECONDS = 3.0

# A board may send any length. This is four times the longest that a person may paste.
A_BOARDS_DESCRIPTION = 4 * MAX_DESCRIPTION_LENGTH
# A title, a place and a company have no limit of a board's either. Most of what reads one stops at
# a length of its own. This is past them all.
A_BOARDS_FIELD = 5 * LONGEST_FOR_THE_RANK
# A check reads all that was sent before it counts. This is the longest text that is taken, and a
# body has room for four times as much: a check that takes the square of the length shows at this.
SENT = MAX_DOCUMENT_LENGTH
# A reply is limited in tokens alone. One is some four characters of English, so this is far past
# it: long enough for a square to show.
A_REPLY = 20 * MAX_TOKENS
SHORT = LONGEST_LINE + 100  # and still longer than a line that is parted at its sentences

PIECES = (
    *("a", "A", "a.", "a@", "5", "5% ", "$5 ", "\u00bd"),
    *(" ", "\n", "\t", "\u0301", "\u200d"),
    *("-", "- ", ".", ". ", ",", ", ", "/", "+", "'", "(", ")", "[1"),
    *("<", "<b>", "<p style='", "/*", "&", "https:.", "www."),
    *("no ", "one ", "I ", "ba md ", "Remote ", "Engineer "),
)


@dataclass(frozen=True)
class Row:
    name: str  # what the text is
    read: Callable[[str], object]
    longest: int
    phrases: tuple[str, ...] = ()  # to repeat beside PIECES: what only such a text opens with

    def texts(self, longest: int) -> Iterator[tuple[str, str]]:
        """Each piece, and the text that repeats it. Letters at the ends keep a run from the trim
        that would take it away."""
        for piece in (*PIECES, *self.phrases):
            repeated = piece * (longest // len(piece) + 1)
            yield piece, f"x{repeated[: longest - 2]}y"


def _refusing(check: Callable[[str], object]) -> Callable[[str], None]:
    """The check of a text that was sent. A refusal is an answer, and any other error is a fault."""

    def read(text: str) -> None:
        with suppress(PydanticCustomError):
            check(text)

    return read


def _pasted_link(text: str) -> None:
    """The text by itself, and as what follows the host of each kind of board."""
    for opening in ("", *BOARD_OPENINGS):
        with suppress(AddressRefused):
            read_address(opening + text)


def _pasted_posting(text: str) -> None:
    with suppress(ValidationError):
        JobToAdd(title="Data Engineer", company="Ottermere", description=text)


def _posted_title(text: str) -> None:
    head = PostingHead(1, text, None, None, None)
    _ = head.title_words, head.role_words, head.role_in_one_spelling
    junior_in(text, words(text))
    training_in(text, words(text))
    without_levels(text)
    wanted_titles(["Data Engineer"]).names(text)


def _resume_for_a_job(text: str) -> None:
    lines = own_lines(text)
    is_in_english(lines)
    whole_sentences(lines, range(1, len(lines) + 1))
    OwnWords(resume=text, skills=text).source_of(text[:MAX_LINE_LENGTH])


BOARD_OPENINGS = [f"https://{host}/" for host in BY_HOST]
HELPED = "Helped 70 people on Windows and macOS. "
LED = "Led a team of 12 analysts and cut costs by 5% at Ottermere"
WOULD_MOVE = Places(
    remote_ok=True, offices=[], states=[], will_relocate=False, relocate_for=["Ottermere"]
)

ROWS = (
    Row(
        "a board's description",
        plain_text,
        A_BOARDS_DESCRIPTION,
        ("<p hidden style='display:none'>ab</p>",),
    ),
    Row("a posting that a person pasted", _pasted_posting, SENT),
    Row("what a model is given of the jobs", found_block, MAX_TEXT_READ, ("</found>",)),
    Row(
        "a posting's title",
        _posted_title,
        A_BOARDS_FIELD,
        ("Senior/Junior Engineer, ", "Trainee to Lead "),
    ),
    Row(
        "a posting's place",
        lambda text: found_for("Austin, TX", [text]),
        A_BOARDS_FIELD,
        ("Austin, TX; ", "London, ON; "),
    ),
    Row("a posting's place, for the search", offers, A_BOARDS_FIELD, ("Austin, TX; ",)),
    Row(
        "a posting's company",
        lambda text: would_move_for(WOULD_MOVE, [text]),
        A_BOARDS_FIELD,
        ("Ottermere Inc. ",),
    ),
    Row(
        "a place that a person looks for",
        lambda text: found_for(text, ["Austin, TX"]),
        MAX_PLACE_LENGTH,
        ("Austin, TX; ",),
    ),
    Row(
        "a title of the profile",
        lambda text: wanted_titles([text]).names("Senior Data Engineer"),
        MAX_TITLE_LENGTH,
        ("VP/Director of Sales; ", "Sr/Data Engineer; "),
    ),
    Row("a pasted link", _pasted_link, LONGEST_ADDRESS - max(map(len, BOARD_OPENINGS))),
    Row("a note, for a model", given_words, MAX_NOTE_LENGTH, ("https://example.com/a ",)),
    Row(
        "a model's answer",
        lambda text: answer_parts(text, {}),
        A_REPLY,
        ("As [1] says ", "[lead 1, 2] "),
    ),
    Row("a resume's file", cleaned, SENT),
    Row("a resume that was sent", _refusing(checked_resume_text), SENT),
    Row("an answer to the interviewer", _refusing(checked_answer), SENT),
    Row("a rule", _refusing(checked_text("a rule", MAX_RULE_LENGTH)), SENT),
    Row("a note", _refusing(checked_writing("a note", MAX_NOTE_LENGTH)), SENT),
    Row("a resume, for a job", _resume_for_a_job, MAX_RESUME_TEXT_LENGTH, (HELPED,)),
    Row(
        "the lines of a resume that a tailored one rests on",
        lambda text: added_fact("Served 70 people", Source(text), in_english=True),
        MOST_SOURCES * LONGEST_SENTENCE + 2 * len("\n\n"),
        (HELPED,),
    ),
    Row(
        "a line of a tailored resume",
        lambda text: added_fact(text, Source(LED), in_english=True),
        LONGEST_TAILORED_LINE,
        (HELPED,),
    ),
)

# What the second test would name, by its file and its name, although it looks into no text of a
# person's or a posting's, and what it does instead.
NOT_READING_THEIRS = {
    "deletion/command.py _person": "reads the number or sign-in id typed with the command",
    "evaluation/interview.py Interviews.interview": "goes once for each question of an interview",
    "evaluation/langsmith_client.py _without_folders": "reads a traceback of the evaluation",
    "evaluation/run_database.py created_at": "reads the name of a database of the evaluation",
    "model_key/check_limits.py CheckLimits._forget_before": "goes over when a key was checked",
    "providers/failed_requests.py never_connected": "goes from an error to its cause",
    "providers/failed_requests.py refused": "reads the code of a provider's error",
    "providers/google.py _answered": "goes from an error to its cause",
    "questions/runs.py _worked_out": "goes once for each request to a model",
    "questions/tools.py RunReading._give": "counts what as_data gives, a lead fewer each time",
    "resumes/text_reading.py _bounded": "joins the parts that a process sends",
    "settings.py origin": "reads a setting of the environment",
    "usage/counting.py _Gathered._tell_of_another_model": "reads a model's name",
    "web/body_limit.py arrived": "joins the parts of a request's body",
}

SOURCE = Path(job_board.__file__).parent
MATCHES = {"findall", "finditer", "fullmatch", "match", "search", "sub", "subn"}


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row.name)
def test_a_long_run_of_one_thing_is_read_at_once(row: Row) -> None:
    for piece, text in row.texts(row.longest):
        # The work of this process alone, since the suite has others run beside it.
        started = time.process_time()
        row.read(text)
        taken = time.process_time() - started
        assert taken < SECONDS, (
            f"{row.name}: {piece!r} repeated to {row.longest:,} characters took {taken:.1f} seconds"
        )


def test_every_function_that_could_be_slow_is_timed_or_reads_no_text_of_theirs() -> None:
    could_be_slow = {
        f"{path.relative_to(SOURCE).as_posix()} {name}"
        for path in SOURCE.rglob("*.py")
        for name in _with_a_pattern_or_while(ast.parse(path.read_text()))
    }
    reached = _started_by(lambda: _read_short_texts(ROWS))

    unread = could_be_slow - reached - NOT_READING_THEIRS.keys()
    assert not unread, (
        f"No row reads a text with {_listed(unread)}. Give each a row in ROWS, by the function "
        "that the service calls, or a phrase in a row there is, that gets to it. If it reads no "
        "text of a person's or a posting's, say so in NOT_READING_THEIRS."
    )
    gone = NOT_READING_THEIRS.keys() - could_be_slow
    assert not gone, f"Out of date in NOT_READING_THEIRS, so delete: {_listed(gone)}"
    timed = NOT_READING_THEIRS.keys() & reached
    assert not timed, (
        f"A row reads a text with it, so delete in NOT_READING_THEIRS: {_listed(timed)}"
    )


def _listed(functions: Iterable[str]) -> str:
    return ", ".join(sorted(functions))


def _read_short_texts(rows: Iterable[Row]) -> None:
    for row in rows:
        for _, text in row.texts(min(row.longest, SHORT)):
            row.read(text)


def _with_a_pattern_or_while(module: ast.Module) -> set[str]:
    """The functions of a module that match a pattern or have a ``while``, by the names that they
    have when they run. One inside another counts alone.
    """
    found: set[str] = set()

    def look(node: ast.AST, function: str, within: str) -> None:
        for child in ast.iter_child_nodes(node):
            match child:
                case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name):
                    look(child, within + name, f"{within}{name}.<locals>.")
                case ast.ClassDef(name=name):
                    look(child, function, f"{within}{name}.")
                case _:
                    if function and _could_be_slow(child):
                        found.add(function)
                    look(child, function, within)

    look(module, "", "")
    return found


def _could_be_slow(node: ast.AST) -> bool:
    match node:
        case ast.While():
            return True
        case ast.Attribute(attr="split", value=ast.Name(id=name)):
            return name == "re" or name.isupper()  # a constant: other texts are split by a word
        case ast.Attribute(attr=name):
            return name in MATCHES
    return False


def _started_by(run: Callable[[], None]) -> set[str]:
    """The functions of the service that start while this runs, named as by the walk."""
    started: set[str] = set()
    monitoring = sys.monitoring
    tool = 4  # one of the two that Python gives to nobody

    def note(code: CodeType, _: int) -> object:
        path = Path(code.co_filename)
        if path.is_relative_to(SOURCE):
            started.add(f"{path.relative_to(SOURCE).as_posix()} {code.co_qualname}")
        return monitoring.DISABLE  # each function once

    monitoring.use_tool_id(tool, "long runs")
    try:
        monitoring.restart_events()
        monitoring.register_callback(tool, monitoring.events.PY_START, note)
        monitoring.set_events(tool, monitoring.events.PY_START)
        run()
    finally:
        monitoring.free_tool_id(tool)
    return started
