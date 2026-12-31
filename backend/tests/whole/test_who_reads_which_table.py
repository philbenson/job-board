"""Which part of the backend may use which table: the rule and its reasons are under "Which part may
use which table" in ``docs/architecture.md``.

A module uses each table that it takes from ``job_board.models``, whether it reads it or writes it.
``Person`` is also the type of who is signed in, and a module that names it only in annotations, or
in an ``Annotated`` that it gives a name to, does not use it. A table reached through
``Base.metadata``, or in SQL written as text, is not seen.

The fetcher writes ``Posting``, ``PostingForm``, ``SettingsBoard`` and ``FetchRun`` too. Its
statements are in Go, and nothing here sees them.
"""

import ast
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
    "InterviewRow": "interview",
    "Checkpoint": "interview",
    "CheckpointBlob": "interview",
    "CheckpointMigration": "interview",
    "CheckpointWrite": "interview",
    "JobDocument": "job_notes",
    "JobNotes": "job_notes",
    "LeadStar": "leads",
    "LeadWeightsRow": "leads",
    "FetchRun": "links",
    "PastedLink": "links",
    "ApplicationUpdate": "marks",
    "LeadMark": "marks",
    "ModelKey": "model_key",
    "Person": "person_row",
    "Posting": "postings",
    "PostingForm": "postings",
    "SettingsBoard": "postings",
    "UnratedRequest": "postings",
    "ProfileRow": "profiles",
    "LeadQuestion": "questions",
    "ResumeRow": "resumes",
    "Score": "scoring",
    "DroppedPosting": "title_filters",
    "FilterWordsRow": "title_filters",
    "ModelUsage": "usage",
    "LeadWriting": "writings",
}
# The parts that read tables they do not own, each with the reason. In most, one statement joins
# them: a list that asked each owner would ask the database once more for each lead.
READERS: Readers = {
    "deletion": (["PastedLink", "Person"], "the person goes, and the boards they linked are kept"),
    "evaluation": (["InterviewRow", "Person"], "it makes up a person, in a database of its own"),
    "leads": (
        ["JobNotes", "Posting", "PostingForm", "Score"],
        "a lead is a posting with its score, and with what the person keeps beside it",
    ),
    "links": (["Posting", "Score"], "a pasted link is shown with what became of it"),
    "marks": (
        ["Posting"],
        "a marked job is shown as it stands today, and a mark or a star is found by its "
        "posting's job",
    ),
    "model_runs": (["LeadQuestion", "LeadWriting"], "whether a run is over is told of both alike"),
    "postings": (
        ["JobDocument", "JobNotes", "LeadMark", "LeadStar", "LeadWriting", "PastedLink", "Score"],
        "it says which postings a score, a mark, a star, a writing, a note or a document covers, "
        "and for whom, and takes what is on a person's own job away with it",
    ),
    "scoring": (
        ["ModelKey", "Person", "ProfileRow", "UnratedRequest"],
        "who is scored is read with their key and profile, and a day's ratings are counted with "
        "the requests that brought none",
    ),
    "title_filters": (["Posting"], "the dropped postings are shown, and counted, as they stand"),
    "web": (["Person"], "a person's row is found, or made, as they sign in"),
    "writings": (["Posting"], "a list of jobs says of each whether something is written"),
}
# The modules that use the postings, each read by somebody who asked whose it takes: one posting
# can belong to one person, and nobody else may see, rate or count it.
USES_POSTINGS = {
    "leads.listing",
    "leads.rank",
    "leads.search_request",
    "links.link_status",
    "marks.reading",
    "postings.duplicates",
    "postings.left_to_rate",
    "postings.own",
    "postings.own_list",
    "postings.pasted",
    "postings.reading",
    "title_filters.preview",
    "writings.listed",
}


def _is_only_a_type(table: str, tree: ast.Module) -> bool:
    """Whether the module names the table only to say what something is."""
    called = {table}  # and any other name that the module gives it
    types: set[ast.AST] = set()
    for node in ast.walk(tree):
        match node:
            case ast.alias(name=name, asname=str(other)) if name == table:
                called.add(other)
            case ast.arg(annotation=said) | ast.AnnAssign(annotation=said) if said:
                types |= {*ast.walk(said)}
            case ast.FunctionDef(returns=said) | ast.AsyncFunctionDef(returns=said) if said:
                types |= {*ast.walk(said)}
            case ast.Subscript(value=ast.Name("Annotated")):
                types |= {*ast.walk(node)}
    return not any(
        called & {getattr(node, "id", None), getattr(node, "attr", None)}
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


def breaches(there_are: Modules, owners: Owners, readers: Readers) -> dict[tuple[str, str], str]:
    """What to say of each use that breaks the rule, by the module and the table it uses."""
    found = {}
    for here, tree in there_are.items():
        part = part_of(here)
        reads, _ = readers.get(part, ([], ""))
        for table in sorted(_used_by(tree) & owners.keys() - {*reads}):
            if (owner := owners[table]) != part:
                found[here, table] = (
                    f"job_board.{here} uses {table}, which {owner} owns. Ask {owner}, by a "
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
        f"{table} has no owner. Name in OWNERS the part that answers for it."
        for table in {*tables} - owners.keys()
    ]
    faults += [f"{x} is no table. Delete it from OWNERS." for x in owners.keys() - {*tables}]
    faults += [
        f"{owner} is no part. Name in OWNERS the one that answers for {table}."
        for table, owner in owners.items()
        if owner not in parts
    ]
    faults += [
        f"{part} no longer reads {table}, or owns it. Delete it from READERS."
        for part, (reads, _) in readers.items()
        for table in reads
        if (part, table) not in used or owners.get(table) == part
    ]
    faults += [
        f"{part} reads tables it does not own, and READERS gives no reason. Give it."
        for part, (_, reason) in readers.items()
        if not reason.strip()
    ]
    return sorted(faults)


def test_the_lists_are_true() -> None:
    faults = faults_of(modules(), TABLES, OWNERS, READERS)
    page = "The lists: Where a new module goes, in docs/changing-the-code.md."
    assert not faults, "\n".join([*faults, page])


def test_no_use_breaks_the_rule() -> None:
    found = breaches(modules(), OWNERS, READERS)
    page = "The rule: Which part may use which table, in docs/architecture.md."
    assert not found, "\n".join([*sorted(found.values()), page])


def test_each_module_that_uses_the_postings_was_read_for_whose_it_takes() -> None:
    using = {name for name, tree in modules().items() if "Posting" in _used_by(tree)}
    assert using == USES_POSTINGS, (
        "A posting can belong to one person. Before you add a module to USES_POSTINGS, see that it "
        "takes nobody else's: read what docs/changing-the-code.md says of `postings`. Take out one "
        "that no longer uses them."
    )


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
    ("here", "text", "table"),
    [
        ("marks", "from job_board.models import Job", "Job"),
        ("marks.late", "from job_board.models import Job", "Job"),
        ("marks", "def late():\n    from job_board.models import Job", "Job"),
        ("marks", "from job_board import models\nselect(models.Job)", "Job"),
        ("listing", "from job_board.models import Person\nselect(Person)", "Person"),
        ("web", "from job_board.models import Person\nmade: Person = Person()", "Person"),
        ("web", "import job_board.models\nselect(job_board.models.Person)", "Person"),
        ("web", "from job_board.models import Person as Someone\nselect(Someone)", "Person"),
    ],
)
def test_one_use_that_breaks_the_rule(here: str, text: str, table: str) -> None:
    found = breaches(_made_up({here: text}), MADE_UP_OWNERS, MADE_UP_READERS)
    ((key, said),) = found.items()
    assert key == (here, table)
    assert said.startswith(f"job_board.{here} uses {table}, which ")


def test_lists_that_are_not_true() -> None:
    owners = {"Job": "jobs", "Person": "somebody", "Gone": "jobs"}
    readers = {"jobs": (["Job"], "its own"), "listing": (["Job", "Person"], "")}
    assert faults_of(_made_up({}), ["Job", "Person", "Star"], owners, readers) == [
        "Gone is no table. Delete it from OWNERS.",
        "Star has no owner. Name in OWNERS the part that answers for it.",
        "jobs no longer reads Job, or owns it. Delete it from READERS.",
        "listing no longer reads Person, or owns it. Delete it from READERS.",
        "listing reads tables it does not own, and READERS gives no reason. Give it.",
        "somebody is no part. Name in OWNERS the one that answers for Person.",
    ]
