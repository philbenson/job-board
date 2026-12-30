"""Which part of the backend may import which: the rule, and the reasons for it, are under
"Which part may import which" in ``docs/architecture.md``.

A part is a package or a module directly under ``job_board``. A web file is one that imports
FastAPI or Starlette, wherever it stands, and each module of the parts in ``WEB``.

Each import is judged by itself. A chain through a third part is not followed, since each
import that makes it is judged too. That importing a module also runs its package's
``__init__.py`` is not counted, and a router made with Starlette's ``Router`` counts as any other
web file.
"""

import ast
from collections import Counter
from collections.abc import Collection, Mapping
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import pytest
from module_imports import imports_of, modules, names_of, part_of, tree_of

type Modules = Mapping[str, ast.Module]
type Parts = Collection[str]
type Order = Mapping[str, Parts]  # shared parts in their order, each with those it imports
type Ties = Mapping[tuple[str, str], str]  # a feature, another that it imports, and the reason
type Lists = tuple[Order, Order, Parts, Ties, Parts, Parts]

# Shared code, in its order: each part imports only what its line names, all of it from before it.
# The web files that every route shares import only the ground and each other.
GROUND: Order = {
    "__init__": [],
    "table_codes": [],
    "writing_kinds": [],
    "unseen_characters": [],
    "plain_words": [],
    "prompt_data": [],
    "model_words": ["unseen_characters"],
    "profile_rules": ["unseen_characters"],
    "published_lengths": ["profile_rules"],
    "company_names": [],
    "settings": [],
    "logging_setup": [],
    "process_memory": [],
    "database": [],
    "models": ["company_names", "table_codes", "writing_kinds"],
}
SHARED: Order = {
    **GROUND,
    # The model providers and the key.
    "providers": ["table_codes"],
    "environment_refusal": ["providers"],
    "model_key": ["database", "models", "providers", "settings", "table_codes"],
    "model_errors": ["model_key", "models", "providers"],
    # What the service is about.
    "titles": ["profile_rules", "unseen_characters"],
    "duplicates": ["models"],
    "profile_sections": ["profile_rules", "published_lengths"],
    "profiles": ["database", "models", "profile_sections"],
    "resumes": ["database", "models", "profile_rules", "published_lengths"],
    "searches": ["company_names", "profile_sections", "profiles", "titles", "unseen_characters"],
    # Asking a model.
    "tool_calls": ["published_lengths"],
    "run_failures": ["model_errors", "model_key", "providers"],
    "on_request": [
        "duplicates",
        "model_key",
        "model_words",
        "models",
        "providers",
        "run_failures",
        "settings",
    ],
    "model_runs": [],
    "usage": ["database", "models", "providers"],
    "writings": ["duplicates", "models", "on_request", "writing_kinds"],
    "writing_state": ["duplicates", "models", "on_request", "writings"],
    "listed_writings": ["duplicates", "models", "on_request", "writing_kinds"],
}
FEATURES: Parts = [
    "briefs",
    "deletion",
    "interview",
    "lead_rank",
    "lead_search",
    "lead_weights",
    "leads",
    "links",
    "marks",
    "questions",
    "scoring",
    "search_turns",
    "standing",
    "stars",
    "tailoring",
    "title_filters",
]
TIES: Ties = {
    ("interview", "marks"): "the interviewer is told why the person passed on jobs",
    ("lead_rank", "scoring"): "the lowest score, to turn a score into a rank",
    ("lead_search", "lead_rank"): "a search asks for pay and for a place as the rank reads them",
    ("leads", "briefs"): "the list says which leads have a brief",
    ("leads", "lead_rank"): "the list is in order of the rank",
    ("leads", "lead_search"): "the list holds what the search asks for",
    ("leads", "search_turns"): "one search of a person's waits for the one before it",
    ("leads", "tailoring"): "the list says which leads have a tailored resume",
    ("marks", "briefs"): "the list of marked jobs says which have a brief",
    ("marks", "leads"): "a marked job is shown as a lead is",
    ("marks", "tailoring"): "the list of marked jobs says which have a tailored resume",
    ("questions", "lead_rank"): "a question may be about the most that a job pays",
    ("questions", "lead_search"): "a question looks for leads as the page does",
    ("questions", "leads"): "a question is about the person's leads",
    ("questions", "marks"): "a question may be about what the person did with a lead",
    ("scoring", "title_filters"): "a batch leaves out what the person's filters drop",
    ("standing", "marks"): "how a lead stands is told by its mark",
}
# The web files that every route shares.
WEB: Parts = [
    "body_limit",
    "health",
    "late_writes",
    "me",
    "people",
    "tokens",
    "told_apart",
    "unreadable_documents",
    "validation_answers",
    "waits",
]
# What starts something: a part, or one module of a feature.
STARTS: Parts = [
    "app",
    "deletion.__main__",
    "deletion.command",
    "evaluation",
    "functions",
    "openapi_description",
    "pages",
    "scoring.__main__",
    "scoring.command",
    "unread_answers",
]

# What breaks the rule today: a module, and the modules it imports so. A line excuses that module
# alone, and no other file of its part. When the list is empty it goes, and
# test_what_is_still_to_go_is_still_there with it.
STILL_TO_GO: Mapping[str, Collection[str]] = {
    "briefs.asking": [
        "profiles",
        "scoring.batch",
        "scoring.posting_text",
        "scoring.profile_text",
        "scoring.selection",
    ],
    "briefs.copied_words": ["profiles", "scoring.profile_text"],
    "briefs.prompt": ["scoring.posting_text"],
    "briefs.routes": ["marks.routes", "marks.saving"],
    "duplicates": ["scoring.unrated_requests"],
    "evaluation.interview": ["profiles"],
    "evaluation.people.back_end_engineer": ["profiles"],
    "evaluation.people.client_services": ["profiles"],
    "evaluation.people.operations_coordinator": ["profiles"],
    "evaluation.person": ["profiles"],
    "evaluation.profile_fields": ["profiles"],
    "evaluation.ratings.labeled_set": ["profiles"],
    "interview.graph": ["profiles"],
    "interview.routes": ["profiles", "resumes.text_routes"],
    "interview.saver": ["database"],
    "interview.tools": ["profiles"],
    "lead_rank": ["lead_weights"],
    "leads": ["lead_weights", "profiles"],
    "marks.reading": ["leads"],
    "marks.saving": ["leads"],
    "marks.update_routes": ["marks.routes"],
    "model_key.providers_route": [
        "briefs.limits",
        "questions.limits",
        "scoring.daily_limit",
        "tailoring.limits",
        "usage.estimates",
    ],
    "model_words": ["resumes.text_rules"],
    "models": [
        "links.addresses",
        "model_key.failure",
        "on_request.failures",
        "resumes.text_rules",
        "usage.purposes",
    ],
    "on_request.taking": ["marks.saving"],
    "providers.anthropic": ["model_key.failure"],
    "providers.google": ["model_key.failure"],
    "providers.openai": ["model_key.failure"],
    "providers.provider": ["model_key.failure"],
    "questions.answer": ["leads"],
    "questions.asking": ["leads"],
    "questions.prompt": ["scoring.posting_text"],
    "questions.routes": ["interview.answer_text", "resumes.text_routes"],
    "questions.tools": ["leads", "profiles", "scoring.batch", "scoring.selection"],
    "resumes.text_reading": ["resumes.upload"],
    "run_failures": ["on_request.failures"],
    "scoring.people": ["profiles"],
    "scoring.profile_text": ["profiles"],
    "scoring.selection": ["links.postings", "profiles"],
    "searches.search": ["profiles"],
    "searches.title_families": ["title_filters.languages"],
    "searches.title_matching": ["title_filters.levels"],
    "standing": ["marks.routes"],
    "stars": ["marks.routes"],
    "tailoring.asking": ["scoring.batch", "scoring.selection"],
    "tailoring.editing": ["marks.saving"],
    "tailoring.prompt": ["scoring.posting_text"],
    "tailoring.routes": ["marks.routes", "resumes.text_routes"],
    "title_filters.checks": ["profiles"],
    "title_filters.routes": ["profiles", "scoring.selection"],
    "usage.counting": ["late_writes"],
    "usage.estimates": [
        "briefs.draft",
        "briefs.model",
        "briefs.prompt",
        "interview.prompt",
        "interview.tools",
        "questions.limits",
        "questions.model",
        "questions.prompt",
        "questions.tools",
        "resumes.text_rules",
        "scoring.batch",
        "scoring.daily_limit",
        "scoring.model",
        "scoring.posting_text",
        "scoring.prompt",
        "tailoring.draft",
        "tailoring.model",
        "tailoring.prompt",
    ],
    "writings": ["marks.saving"],
}

LISTS = (GROUND, SHARED, FEATURES, TIES, WEB, STARTS)


def _taken_by(tree: ast.Module, there_are: Modules) -> set[str]:
    """The modules of the package that this one imports, whole or for a name in them."""
    names = [name.partition(".")[2] for name in imports_of(tree) if part_of(name) == "job_board"]
    modules_named = {name if name in there_are else name.rpartition(".")[0] for name in names}
    return modules_named & there_are.keys()


def _may_import(part: str, lists: Lists) -> set[str]:
    """The other parts that a part may import. One in none of the lists is taken for a feature."""
    ground, shared, _, ties, web, _ = lists
    if part in ground:
        return {*ground[part]}
    if part in shared:
        return {*shared[part], *web}
    if part in web:
        return {*ground, *web}
    return {*shared, *web, *(other for one, other in ties if one == part)}


def breaches(there_are: Modules, lists: Lists) -> dict[tuple[str, str], str]:
    """What to say of each import that breaks the rule, by the module and what it imports."""
    _, shared, _, _, web, starts = lists
    start_files = {name for name in there_are if name in starts or part_of(name) in starts}
    routers = {name for name, tree in there_are.items() if "APIRouter" in names_of(tree)}
    web_files = {
        name
        for name, tree in there_are.items()
        if part_of(name) in web or {"fastapi", "starlette"} & {part_of(x) for x in imports_of(tree)}
    }

    found = {}
    for here, tree in there_are.items():
        mine = part_of(here)
        for there in sorted(_taken_by(tree, there_are)):
            theirs = part_of(there)
            if there in start_files and here not in start_files:
                why = "Only a start imports a start: move what both need out of it"
            elif there in routers and here != "app":
                why = "Only app.py imports a file with a router: move what both need out of it"
            elif here in start_files:
                continue  # a start imports anything else
            elif there in web_files and here not in web_files:
                why = "Only a web file imports a web file: move what both need out of it"
            elif theirs == mine or theirs in _may_import(mine, lists):
                continue
            elif mine in shared and theirs not in shared:
                why = "Shared code imports only shared code: move what both need there"
            elif mine in shared:
                why = (
                    "Shared code imports only what its line in SHARED names, all of it from "
                    "before it: move what both need, or add it to the line"
                )
            elif mine in web:
                why = (
                    "The web files that every route shares import only the ground and each "
                    "other: move what both need to the ground"
                )
            else:
                why = (
                    "A feature imports another only where TIES gives the reason: move what both "
                    "need to shared code, or add it there"
                )
            found[here, there] = f"job_board.{here} imports job_board.{there}. {why}."
    return found


def faults_of(there_are: Modules, lists: Lists) -> list[str]:
    """What the lists say that is not so, or not allowed."""
    _, shared, features, ties, web, starts = lists
    parts = {part_of(name) for name in there_are}
    listed = Counter([*shared, *features, *web, *starts])
    faults = [
        f"{part} is in no list. Put it in FEATURES, SHARED, WEB or STARTS."
        for part in parts - {*listed}
    ]
    faults += [f"{part} is in two lists. Keep one." for part in listed if listed[part] > 1]
    faults += [
        f"{x} is listed and is not there. Delete it." for x in {*listed} - parts - {*there_are}
    ]

    order = list(shared)
    lines = [(part, other) for part, before in shared.items() for other in before]
    faults += [
        f"{part} imports {other}, which does not stand before it in SHARED. Move one of the two."
        for part, other in lines
        if other not in order[: order.index(part)]
    ]
    imported = {
        (part_of(name), part_of(taken))
        for name, tree in there_are.items()
        for taken in _taken_by(tree, there_are)
    }
    faults += [
        f"{part} no longer imports {other}. Delete it from SHARED or TIES."
        for part, other in {*lines, *ties} - imported
    ]
    try:
        TopologicalSorter({one: [b for a, b in ties if a == one] for one, _ in ties}).prepare()
    except CycleError as error:
        circle = " imports ".join(reversed(error.args[1]))
        faults.append(f"TIES makes a circle: {circle}. End one of them.")
    return sorted(faults)


def test_the_lists_are_true() -> None:
    faults = faults_of(modules(), LISTS)
    page = "The lists: Where a new module goes, in docs/changing-the-code.md."
    assert not faults, "\n".join([*faults, page])


def test_no_import_breaks_the_rule() -> None:
    found = breaches(modules(), LISTS)
    known = {(here, there) for here, taken in STILL_TO_GO.items() for there in taken}
    new = sorted(found[key] for key in found.keys() - known)
    assert not new, "\n".join(
        [*new, "The rule: Which part may import which, in docs/architecture.md."]
    )


def test_what_is_still_to_go_is_still_there() -> None:
    found = breaches(modules(), LISTS)
    gone = [
        f"{here} no longer breaks the rule with {there}. Delete it from its line of STILL_TO_GO."
        for here, taken in STILL_TO_GO.items()
        for there in taken
        if (here, there) not in found
    ]
    assert not gone, "\n".join(gone)


# A made-up package that keeps the rule, and what one more import in one file of it breaks.
MADE_UP_LISTS: Lists = (
    {"words": [], "sessions": []},
    {"words": [], "sessions": [], "key": ["words"], "jobs": ["words"], "runs": ["jobs", "words"]},
    ["briefs", "links", "marks"],
    {("marks", "briefs"): "a marked job says whether it has a brief"},
    ["people"],
    ["app", "marks.command"],
)
KEEPS_THE_RULE = {
    "app": "import job_board.key.routes, job_board.marks.routes",
    "briefs": "from job_board import jobs",
    "jobs": "from job_board.words import plain",
    "key": "from job_board.words import plain",
    "key.routes": "from fastapi import APIRouter\nfrom job_board import key, people",
    "links": "from job_board.runs import start",
    "marks.answers": "from starlette.responses import Response",
    "marks.command": "from job_board.marks.saving import save",
    "marks.routes": "from fastapi import APIRouter\nfrom job_board.marks import answers, saving",
    "marks.saving": "from job_board.briefs import has_brief",
    "people": "from fastapi import Request\nfrom job_board.sessions import session",
    "runs": "from job_board import jobs, words",
    "sessions": "from fastapi import Request",
    "words": "",
}


def _made_up(changed: Mapping[str, str]) -> Modules:
    return {name: ast.parse(text) for name, text in {**KEEPS_THE_RULE, **changed}.items()}


def test_a_package_that_keeps_the_rule() -> None:
    assert breaches(_made_up({}), MADE_UP_LISTS) == {}
    assert faults_of(_made_up({}), MADE_UP_LISTS) == []


@pytest.mark.parametrize(
    ("here", "there", "clause"),
    [
        ("words", "jobs", "Shared code imports only what its line"),  # it stands later
        ("runs", "key", "Shared code imports only what its line"),  # before it, but not named
        ("jobs", "briefs", "Shared code imports only shared code"),
        ("key.routes", "briefs", "Shared code imports only shared code"),  # its routes too
        ("sessions", "people", "Shared code imports only shared code"),  # the ground's too
        ("links", "briefs", "A feature imports another only"),
        ("briefs", "marks.saving", "A feature imports another only"),  # a tie goes one way
        ("people", "jobs", "The web files that every route shares import only"),
        ("jobs", "people", "Only a web file imports"),
        ("marks.saving", "marks.answers", "Only a web file imports"),  # within one part too
        ("marks.routes", "key.routes", "Only app.py imports"),
        ("marks.command", "marks.routes", "Only app.py imports"),  # not even another start
        ("marks.routes", "marks.command", "Only a start imports"),
    ],
)
def test_one_import_that_breaks_the_rule(here: str, there: str, clause: str) -> None:
    files = _made_up({here: f"{KEEPS_THE_RULE[here]}\nimport job_board.{there}"})
    (key, said), *others = breaches(files, MADE_UP_LISTS).items()
    assert (key, others) == ((here, there), [])
    assert said.startswith(f"job_board.{here} imports job_board.{there}. {clause}")


def test_a_relative_import_is_refused_with_the_name_of_its_file(tmp_path: Path) -> None:
    file = tmp_path / "late.py"
    file.write_text("def late():\n    from . import limits")
    with pytest.raises(AssertionError, match=r"late\.py: write the whole name"):
        tree_of(file)


def test_lists_that_are_not_true() -> None:
    ground, shared, _, ties, web, starts = MADE_UP_LISTS
    wrong = (
        ground,
        {**shared, "key": ["runs", "words"], "gone": []},
        ["briefs", "marks", "people"],
        {**ties, ("briefs", "links"): "a reason", ("links", "marks"): "a reason"},
        web,
        starts,
    )
    files = _made_up({"briefs": "import job_board.links", "links": "import job_board.marks.saving"})
    assert faults_of(files, wrong) == [
        "TIES makes a circle: marks imports briefs imports links imports marks. End one of them.",
        "gone is listed and is not there. Delete it.",
        "key imports runs, which does not stand before it in SHARED. Move one of the two.",
        "key no longer imports runs. Delete it from SHARED or TIES.",
        "links is in no list. Put it in FEATURES, SHARED, WEB or STARTS.",
        "people is in two lists. Keep one.",
    ]
