"""Which part of the backend may use which table: the rule, and the reasons for it, are under
"Which part may use which table" in ``docs/architecture.md``.

A module uses each table that it takes from ``job_board.models``. Whether it reads the table or
writes it is not told apart. ``Person`` is also the type of who is signed in, and a module that
names it only in annotations, or in an ``Annotated`` that it gives a name to, does not use it.

The fetcher writes ``Posting``, ``PostingForm``, ``SettingsBoard`` and ``FetchRun`` too. Its
statements are in Go, and nothing here sees them.
"""

import ast
from collections import defaultdict
from collections.abc import Collection, Mapping

import pytest
from module_imports import imports_of, modules, names_of, part_of

from job_board.models import Base

type Modules = Mapping[str, ast.Module]
type Owners = Mapping[str, str]  # each table, and the part that answers for it
type Readers = Mapping[str, tuple[Collection[str], str]]  # a part, what it reads, and the reason

TABLES = {mapper.class_.__name__ for mapper in Base.registry.mappers}
OWNERS: Owners = {
    "LeftBoard": "deletion",
    "Posting": "duplicates",
    "PostingForm": "duplicates",
    "SettingsBoard": "duplicates",
    "InterviewRow": "interview",
    "Checkpoint": "interview",
    "CheckpointBlob": "interview",
    "CheckpointMigration": "interview",
    "CheckpointWrite": "interview",
    "LeadWeightsRow": "lead_weights",
    "FetchRun": "links",
    "PastedLink": "links",
    "ApplicationUpdate": "marks",
    "LeadMark": "marks",
    "ModelKey": "model_key",
    "Person": "people",
    "ProfileRow": "profiles",
    "LeadQuestion": "questions",
    "ResumeRow": "resumes",
    "Score": "scoring",
    "UnratedRequest": "scoring",
    "LeadStar": "stars",
    "DroppedPosting": "title_filters",
    "FilterWordsRow": "title_filters",
    "ModelUsage": "usage",
    "LeadWriting": "writings",
}
# The parts that read tables they do not own, each with the reason. In most, one statement joins
# them: a list that asked each owner would ask the database once more for each lead.
READERS: Readers = {
    "deletion": (["PastedLink"], "the boards a person linked are kept as the person goes"),
    "duplicates": (
        ["LeadMark", "LeadStar", "LeadWriting", "PastedLink", "Score"],
        "it says which postings a score, a mark, a star or a writing covers, and for whom",
    ),
    "evaluation": (["InterviewRow", "Person"], "it makes up a person, in a database of its own"),
    "lead_rank": (["Posting", "Score"], "a rank is made of the posting and its score"),
    "lead_search": (["Posting", "Score"], "a search asks for things of both at once"),
    "leads": (["Posting", "PostingForm", "Score"], "a lead is a posting with its score"),
    "links": (["LeadMark", "Posting", "Score"], "a pasted link is shown with what became of it"),
    "marks": (["Posting"], "a marked job is shown as it stands today"),
    "on_request": (["LeadQuestion", "LeadWriting"], "whether a run is over is told of both alike"),
    "scoring": (["ModelKey", "ProfileRow"], "who is scored is read with their key and profile"),
    "title_filters": (["Posting"], "the dropped postings are shown, and counted, as they stand"),
}

# What breaks the rule today: a table, and the parts that use it and are not in READERS for it.
# This list only gets shorter: an owner answers in the part's place, or the part goes to READERS
# with its reason. When it is empty it goes, with what reads it.
STILL_TO_GO: Mapping[str, Collection[str]] = {
    "DroppedPosting": ["scoring"],
    "LeadWriting": ["briefs", "listed_writings", "tailoring"],
    "ModelKey": ["functions", "model_errors", "on_request"],
    "Person": ["deletion", "late_writes", "links", "marks", "scoring"],
    "Posting": [
        "listed_writings",
        "on_request",
        "questions",
        "scoring",
        "standing",
        "stars",
        "writing_state",
        "writings",
    ],
    "PostingForm": ["questions"],
    "ProfileRow": ["leads"],
    "ResumeRow": ["on_request"],
}


def _is_only_a_type(table: str, tree: ast.Module) -> bool:
    """Whether the module names the table only to say what something is."""
    types: set[ast.AST] = set()
    for node in ast.walk(tree):
        match node:
            case ast.arg(annotation=said) | ast.AnnAssign(annotation=said) if said:
                types |= {*ast.walk(said)}
            case ast.FunctionDef(returns=said) | ast.AsyncFunctionDef(returns=said) if said:
                types |= {*ast.walk(said)}
            case ast.Subscript(value=ast.Name("Annotated")):
                types |= {*ast.walk(node)}
    return not any(
        table in (getattr(node, "id", None), getattr(node, "attr", None))
        for node in ast.walk(tree)
        if node not in types
    )


def _used_by(tree: ast.Module) -> set[str]:
    """The names that the module takes from the tables' module, tables or not."""
    used = {
        name.removeprefix("job_board.models.")
        for name in imports_of(tree)
        if name.startswith("job_board.models.")
    }
    if "job_board.models" in imports_of(tree):  # taken whole, for whichever names it reads
        used |= {*names_of(tree)}
    if "Person" in used and _is_only_a_type("Person", tree):
        used.remove("Person")
    return used


def breaches(
    there_are: Modules, owners: Owners, readers: Readers
) -> dict[tuple[str, str], list[str]]:
    """What to say of each use that breaks the rule, by the table and the part that uses it."""
    found = defaultdict(list)
    for name, tree in there_are.items():
        part = part_of(name)
        reads, _ = readers.get(part, ([], ""))
        for table in sorted(_used_by(tree) & owners.keys() - {*reads}):
            if (owner := owners[table]) != part:
                found[table, part].append(
                    f"job_board.{name} uses {table}, which {owner} owns. Ask {owner}, by a "
                    "function or a condition to join on, or give the reason in READERS."
                )
    return found


def faults_of(
    there_are: Modules, tables: Collection[str], owners: Owners, readers: Readers
) -> list[str]:
    """What the lists say that is not so."""
    parts = {part_of(name) for name in there_are}
    used = {(part_of(name), table) for name, tree in there_are.items() for table in _used_by(tree)}
    faults = [
        f"{table} has no owner. Name in OWNERS the part that writes it."
        for table in {*tables} - owners.keys()
    ]
    faults += [f"{x} is no table. Delete it from OWNERS." for x in owners.keys() - {*tables}]
    faults += [
        f"{owner} is no part. Name in OWNERS the one that writes {table}."
        for table, owner in owners.items()
        if owner not in parts
    ]
    faults += [
        f"{part} no longer reads {table}, or owns it. Delete it from READERS."
        for part, (reads, _) in readers.items()
        for table in reads
        if (part, table) not in used or owners.get(table) == part
    ]
    return sorted(faults)


def test_the_lists_are_true() -> None:
    faults = faults_of(modules(), TABLES, OWNERS, READERS)
    assert not faults, "\n".join(faults)


def test_no_use_breaks_the_rule() -> None:
    found = breaches(modules(), OWNERS, READERS)
    known = {(table, part) for table, parts in STILL_TO_GO.items() for part in parts}
    new = sorted(said for key in found.keys() - known for said in found[key])
    page = "The rule: Which part may use which table, in docs/architecture.md."
    assert not new, "\n".join([*new, page])


def test_what_is_still_to_go_is_still_there() -> None:
    found = breaches(modules(), OWNERS, READERS)
    gone = [
        f"{part} no longer breaks the rule with {table}. Delete it from STILL_TO_GO."
        for table, parts in STILL_TO_GO.items()
        for part in parts
        if (table, part) not in found
    ]
    assert not gone, "\n".join(gone)


# A made-up package that keeps the rule, and what breaks it in the place of one of its files.
MADE_UP_OWNERS = {"Job": "jobs", "Person": "people"}
MADE_UP_READERS = {"listing": (["Job"], "a list of jobs")}
KEEPS_THE_RULE = {
    "jobs": "from job_board.models import Job",
    "listing": "from job_board.models import Job",
    "marks": "from job_board.models import KINDS, Person\ndef mark(person: Person) -> Person: ...",
    "people": "from job_board.models import Person\nmade = Person()",
    "web": "from job_board import models\nSignedIn = Annotated[models.Person, signed_in]",
}


def _made_up(changed: Mapping[str, str]) -> Modules:
    return {name: ast.parse(text) for name, text in {**KEEPS_THE_RULE, **changed}.items()}


def test_a_package_that_keeps_the_rule() -> None:
    assert breaches(_made_up({}), MADE_UP_OWNERS, MADE_UP_READERS) == {}
    assert faults_of(_made_up({}), {"Job", "Person"}, MADE_UP_OWNERS, MADE_UP_READERS) == []


@pytest.mark.parametrize(
    ("part", "text", "table"),
    [
        ("marks", "from job_board.models import Job", "Job"),
        ("marks", "def late():\n    from job_board.models import Job", "Job"),
        ("marks", "from job_board import models\nselect(models.Job)", "Job"),
        ("listing", "from job_board.models import Person\nselect(Person)", "Person"),
        ("web", "from job_board.models import Person\nmade: Person = Person()", "Person"),
        ("web", "import job_board.models\nselect(job_board.models.Person)", "Person"),
    ],
)
def test_one_use_that_breaks_the_rule(part: str, text: str, table: str) -> None:
    found = breaches(_made_up({part: text}), MADE_UP_OWNERS, MADE_UP_READERS)
    ((key, said),) = found.items()
    assert key == (table, part)
    assert said[0].startswith(f"job_board.{part} uses {table}, which ")


def test_lists_that_are_not_true() -> None:
    owners = {"Job": "jobs", "Person": "somebody", "Gone": "jobs"}
    readers = {"jobs": (["Job"], "its own"), "listing": (["Job", "Person"], "a list of jobs")}
    assert faults_of(_made_up({}), ["Job", "Person", "Star"], owners, readers) == [
        "Gone is no table. Delete it from OWNERS.",
        "Star has no owner. Name in OWNERS the part that writes it.",
        "jobs no longer reads Job, or owns it. Delete it from READERS.",
        "listing no longer reads Person, or owns it. Delete it from READERS.",
        "somebody is no part. Name in OWNERS the one that writes Person.",
    ]
