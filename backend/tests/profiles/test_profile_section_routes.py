"""Saving and reading the profile's sections through their routes."""

import asyncio
import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from profile_requests import NEW_PROFILE, REFUSED_BODY, Someone, client_for
from settings_for_tests import make_settings
from table_rows import run

from job_board.app import create_app
from job_board.profiles.profile import Profile


@dataclass(frozen=True)
class Section:
    path: str
    key: str  # where the section sits in the document and the answer
    sent: dict[str, Any]
    answer: dict[str, Any]  # what the rules leave of what was sent


SECTIONS = {
    "title range": Section(
        "/profile/title-range",
        "title_range",
        {
            "nearby_titles": [" Senior designer ", "senior DESIGNER", "Design lead"],
            "lower_level_ok": True,
        },
        {"nearby_titles": ["Senior designer", "Design lead"], "lower_level_ok": True},
    ),
    "places": Section(
        "/profile/places",
        "places",
        {
            "remote_ok": False,
            "offices": [{"city": "Lisbon", "days_a_week": 3}, {"city": "LISBON", "days_a_week": 5}],
            "states": ["ny", "NY", "dc"],
            "will_relocate": False,
            "relocate_for": ["Example Company"],
        },
        {
            "remote_ok": False,
            "offices": [{"city": "Lisbon", "days_a_week": 3}],
            "states": ["NY", "DC"],
            "will_relocate": False,
            "relocate_for": ["Example Company"],
        },
    ),
    "pay": Section(
        "/profile/pay",
        "pay",
        {"floor_usd": 120_000, "ask_usd": 150_000},
        {"floor_usd": 120_000, "ask_usd": 150_000},
    ),
    "skills": Section(
        "/profile/skills",
        "skills",
        {"skills": [{"name": "Python", "years": 0}, {"name": "python ", "years": 9}]},
        {"skills": [{"name": "Python", "years": 0}]},
    ),
    "gaps": Section(
        "/profile/gaps",
        "gaps",
        {"apply_with": ["No degree", "NO DEGREE"], "trade_offs": []},
        {"apply_with": ["No degree"], "trade_offs": []},
    ),
    "deal-breakers": Section(
        "/profile/deal-breakers",
        "deal_breakers",
        {
            "industries": ["Gambling"],
            "company_sizes": ["1-10", "10001+", "1-10"],
            "no_agencies": True,
        },
        {"industries": ["Gambling"], "company_sizes": ["1-10", "10001+"], "no_agencies": True},
    ),
    "companies": Section(
        "/profile/companies",
        "companies",
        {
            "watch": ["Example Company", "example company"],
            "applied": [
                {"company": "Example Company", "title": "Designer"},
                {"company": "Example Company", "title": "Writer"},
                {"company": "example company", "title": "DESIGNER"},
            ],
        },
        {
            "watch": ["Example Company"],
            "applied": [
                {"company": "Example Company", "title": "Designer"},
                {"company": "Example Company", "title": "Writer"},
            ],
        },
    ),
    "own rules": Section(
        "/profile/own-rules",
        "own_rules",
        {"rules": ["No roles that need a car", "no roles that need a car"]},
        {"rules": ["No roles that need a car"]},
    ),
}


def test_every_section_but_the_target_titles_is_in_these_tests() -> None:
    # The target titles have their own route tests.
    assert {section.key for section in SECTIONS.values()} == (
        set(Profile.model_fields) - {"target_titles"}
    )


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


@pytest.fixture
def someone_else(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


def store(someone: Someone, document: dict[str, Any]) -> None:
    run(
        someone.database_url,
        "INSERT INTO profiles (person_id, document) VALUES (:person, CAST(:document AS jsonb))",
        person=someone.person_id(),
        document=json.dumps(document),
    )


@pytest.mark.parametrize("section", SECTIONS.values(), ids=SECTIONS.keys())
async def test_saves_each_section_as_its_rules_leave_it_and_reads_it_back(
    someone: Someone, migrated_database_url: str, section: Section
) -> None:
    async with client_for(migrated_database_url) as client:
        saved = await client.put(section.path, json=section.sent, headers=someone.headers)
        read = await client.get("/profile", headers=someone.headers)

    assert saved.status_code == 200
    assert saved.json() == read.json() == {**NEW_PROFILE, section.key: section.answer}
    assert [row.document for row in someone.stored()] == [{section.key: section.answer}]


@pytest.mark.parametrize("section", SECTIONS.values(), ids=SECTIONS.keys())
async def test_a_document_with_keys_this_code_does_not_know_reads_and_a_save_leaves_them_be(
    someone: Someone, migrated_database_url: str, section: Section
) -> None:
    others = {other.key: other.answer for other in SECTIONS.values() if other != section}
    before = {
        "target_titles": ["Designer"],
        **others,
        "later": {"anything": [1, 2]},  # a section of newer code
        "pace": {"leads_per_day": 10, "brief_from_score": 4},  # one of older code, since taken out
    }
    async with client_for(migrated_database_url) as client:
        await client.get("/me", headers=someone.headers)  # adds the person's row
        store(someone, before)
        read = await client.get("/profile", headers=someone.headers)
        saved = await client.put(section.path, json=section.sent, headers=someone.headers)

    known = {**NEW_PROFILE, "target_titles": ["Designer"], **others}
    assert read.json() == known
    assert saved.json() == {**known, section.key: section.answer}
    assert [row.document for row in someone.stored()] == [{**before, section.key: section.answer}]


@pytest.mark.parametrize("stored_first", [False, True], ids=["no profile yet", "a profile already"])
async def test_saves_of_every_section_at_once_all_survive_in_the_one_row(
    someone: Someone, migrated_database_url: str, stored_first: bool
) -> None:
    before = {"later": {"anything": [1, 2]}} if stored_first else {}
    async with client_for(migrated_database_url) as client:
        await client.get("/me", headers=someone.headers)  # adds the person's row
        if stored_first:
            store(someone, before)
        answers = await asyncio.gather(
            client.put(
                "/profile/target-titles", json={"titles": ["Designer"]}, headers=someone.headers
            ),
            *(
                client.put(section.path, json=section.sent, headers=someone.headers)
                for section in SECTIONS.values()
            ),
        )

    assert [answer.status_code for answer in answers] == [200] * (len(SECTIONS) + 1)
    every = {"target_titles": ["Designer"]} | {
        section.key: section.answer for section in SECTIONS.values()
    }
    assert [row.document for row in someone.stored()] == [before | every]


async def test_a_stored_text_that_shows_nothing_reads_and_its_section_saves_once_it_is_gone(
    someone: Someone, migrated_database_url: str
) -> None:
    # Such a text was taken before the characters that show nothing were known to the check.
    python = {"name": "Python", "years": 5}
    unseen = {"name": "\u3164", "years": 2}
    before = {
        "skills": {"skills": [python, unseen]},
        "own_rules": {"rules": ["\u2800", "\u20dd"]},
    }
    pay = SECTIONS["pay"].answer
    async with client_for(migrated_database_url) as client:
        await client.get("/me", headers=someone.headers)
        store(someone, before)
        read = await client.get("/profile", headers=someone.headers)
        beside = await client.put(
            "/profile/pay", json=SECTIONS["pay"].sent, headers=someone.headers
        )
        kept = await client.put("/profile/skills", json=before["skills"], headers=someone.headers)
        cleared = await client.put(
            "/profile/skills", json={"skills": [python]}, headers=someone.headers
        )

    assert (read.status_code, read.json()) == (200, {**NEW_PROFILE, **before})
    assert (beside.status_code, beside.json()) == (200, {**NEW_PROFILE, **before, "pay": pay})
    assert kept.status_code == 422
    assert [problem["loc"] for problem in kept.json()["detail"]] == [["body", "skills", 1, "name"]]
    assert cleared.status_code == 200
    stored = {**before, "skills": {"skills": [python]}, "pay": pay}
    assert [row.document for row in someone.stored()] == [stored]


async def test_a_stored_text_keeps_a_long_run_of_marks_until_its_section_is_saved_again(
    someone: Someone, migrated_database_url: str
) -> None:
    # The checks once took any number of marks in a row. Of the second text a save keeps
    # thirty marks that show nothing alone, and drops the one that does.
    marked = "G\u00f3" + "\u0301" * 60
    alone = "\u0316" * 30 + "\u302e"
    before = {"own_rules": {"rules": [marked, alone]}}
    async with client_for(migrated_database_url) as client:
        await client.get("/me", headers=someone.headers)
        store(someone, before)
        read = await client.get("/profile", headers=someone.headers)
        saved = await client.put(
            "/profile/own-rules", json={"rules": [marked]}, headers=someone.headers
        )

    assert (read.status_code, read.json()) == (200, {**NEW_PROFILE, **before})
    assert saved.status_code == 200
    assert saved.json()["own_rules"] == {"rules": ["G\u00f3" + "\u0301" * 29]}


async def test_a_save_beside_a_stored_section_todays_rules_refuse_fails_and_stores_nothing(
    someone: Someone, migrated_database_url: str
) -> None:
    # Written under a looser rule, say, before a limit was tightened without
    # migrating the stored documents.
    before = {"skills": {"skills": [{"name": "Python", "years": 61}]}}
    async with client_for(migrated_database_url, raise_app_exceptions=False) as client:
        await client.get("/me", headers=someone.headers)
        store(someone, before)
        saved = await client.put("/profile/pay", json=SECTIONS["pay"].sent, headers=someone.headers)

    assert saved.status_code == 500
    assert [row.document for row in someone.stored()] == [before]


@pytest.mark.parametrize("section", SECTIONS.values(), ids=SECTIONS.keys())
async def test_a_section_one_person_saves_is_not_another_persons(
    someone: Someone, someone_else: Someone, migrated_database_url: str, section: Section
) -> None:
    async with client_for(migrated_database_url) as client:
        await client.put(section.path, json=section.sent, headers=someone.headers)
        theirs = await client.get("/profile", headers=someone_else.headers)

    assert theirs.json() == NEW_PROFILE
    assert someone_else.stored() == []


async def test_reads_a_stored_section_holding_a_key_this_code_does_not_know(
    someone: Someone, migrated_database_url: str
) -> None:
    async with client_for(migrated_database_url) as client:
        await client.get("/me", headers=someone.headers)
        store(someone, {"pay": {"floor_usd": 1, "ask_usd": 2, "currency": "EUR"}})
        read = await client.get("/profile", headers=someone.headers)

    assert read.status_code == 200
    assert read.json() == {**NEW_PROFILE, "pay": {"floor_usd": 1, "ask_usd": 2}}


def section_body(name: str, **changes: Any) -> dict[str, Any]:
    return {**SECTIONS[name].sent, **changes}


@pytest.mark.parametrize(
    ("path", "body", "loc", "rule"),
    [
        (
            "/profile/title-range",
            section_body("title range", nearby_titles=["Quoted", "​"]),
            ["body", "nearby_titles", 1],
            "A nearby title cannot be blank",
        ),
        (
            "/profile/title-range",
            section_body("title range", nearby_titles=[f"Quoted {n}" for n in range(21)]),
            ["body", "nearby_titles"],
            "You can list at most 20 nearby titles",
        ),
        (
            "/profile/places",
            section_body("places", offices=[{"city": "Quoted " + "x" * 100, "days_a_week": 1}]),
            ["body", "offices", 0, "city"],
            "A city can be at most 100 characters",
        ),
        (
            "/profile/places",
            section_body("places", states=["NY", "QU"]),
            ["body", "states", 1],
            "A state must be the two-letter postal code of a US state or DC",
        ),
        (
            "/profile/places",
            section_body("places", will_relocate=True, relocate_for=["Quoted Company"]),
            ["body", "relocate_for"],
            "List companies you would move for only if you would not move otherwise",
        ),
        (
            "/profile/pay",
            {"floor_usd": 150_000, "ask_usd": 140_000},
            ["body", "ask_usd"],
            "The ask cannot be below the floor",
        ),
        (
            "/profile/skills",
            {"skills": [{"name": "Quoted " + "x" * 60, "years": 1}]},
            ["body", "skills", 0, "name"],
            "A skill can be at most 60 characters",
        ),
        (
            "/profile/gaps",
            {"apply_with": ["Quoted"], "trade_offs": ["Quoted", "\t"]},
            ["body", "trade_offs", 1],
            "A trade-off cannot be blank",
        ),
        (
            "/profile/deal-breakers",
            section_body("deal-breakers", industries=[f"Quoted {n}" for n in range(31)]),
            ["body", "industries"],
            "You can list at most 30 industries",
        ),
        (
            "/profile/companies",
            {"watch": [], "applied": [{"company": "Quoted", "title": " "}]},
            ["body", "applied", 0, "title"],
            "A job title cannot be blank",
        ),
        (
            "/profile/pay",
            {"floor_usd": 150_000, "ask_usd": 10_000_001},
            ["body", "ask_usd"],
            "Input should be less than or equal to 10000000",
        ),
        (
            "/profile/own-rules",
            {"rules": ["Quoted " + "x" * 300]},
            ["body", "rules", 0],
            "A rule can be at most 300 characters",
        ),
    ],
    ids=[
        "a blank nearby title",
        "too many nearby titles",
        "a city too long",
        "an unknown state",
        "companies to move for while moving anyway",
        "an ask below the floor",
        "a skill too long",
        "a blank trade-off",
        "too many industries",
        "a blank job title applied for",
        "an ask past the highest there can be",
        "a rule too long",
    ],
)
async def test_refuses_a_section_breaking_a_rule_quoting_nothing_and_storing_nothing(
    someone: Someone,
    migrated_database_url: str,
    path: str,
    body: dict[str, Any],
    loc: list[str | int],
    rule: str,
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.put(path, json=body, headers=someone.headers)

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert set(error) == {"type", "loc", "msg"}
    assert (error["msg"], error["loc"]) == (rule, loc)
    for sent in ("Quoted", "QU", "140000"):
        assert sent not in response.text
    assert someone.stored() == []


@pytest.mark.parametrize(
    ("path", "body", "loc", "kind"),
    [
        ("/profile/pay", {"floor_usd": "100", "ask_usd": 200}, ["body", "floor_usd"], "int_type"),
        ("/profile/pay", {"floor_usd": 1.5, "ask_usd": 200}, ["body", "floor_usd"], "int_type"),
        ("/profile/pay", {"floor_usd": True, "ask_usd": 200}, ["body", "floor_usd"], "int_type"),
        ("/profile/pay", {"floor_usd": 100}, ["body", "ask_usd"], "missing"),
        (
            "/profile/pay",
            {"floor_usd": 1, "ask_usd": 2, "bonus_usd": 3},
            ["body"],
            "extra_forbidden",
        ),
        (
            "/profile/target-titles",
            {"titles": ["Designer"], "nearby_titles": []},
            ["body"],
            "extra_forbidden",
        ),
        (
            "/profile/places",
            section_body("places", remote_ok="true"),
            ["body", "remote_ok"],
            "bool_type",
        ),
        (
            "/profile/places",
            section_body("places", offices=[{"city": "Lisbon", "days_a_week": "2"}]),
            ["body", "offices", 0, "days_a_week"],
            "int_type",
        ),
        (
            "/profile/places",
            section_body("places", offices=[{"city": "Lisbon", "days_a_week": 2, "desk": 1}]),
            ["body", "offices", 0],
            "extra_forbidden",
        ),
        (
            "/profile/title-range",
            section_body("title range", nearby_titles="Designer"),
            ["body", "nearby_titles"],
            "list_type",
        ),
        (
            "/profile/skills",
            {"skills": [{"name": "Python", "years": 1.5}]},
            ["body", "skills", 0, "years"],
            "int_type",
        ),
        (
            "/profile/deal-breakers",
            section_body("deal-breakers", company_sizes=["huge"]),
            ["body", "company_sizes", 0],
            "literal_error",
        ),
        (
            "/profile/deal-breakers",
            section_body("deal-breakers", company_sizes=[10]),
            ["body", "company_sizes", 0],
            "literal_error",
        ),
        (
            "/profile/deal-breakers",
            section_body("deal-breakers", no_agencies=1),
            ["body", "no_agencies"],
            "bool_type",
        ),
    ],
    ids=[
        "a number as text",
        "a fraction",
        "a boolean as a number",
        "a missing field",
        "a field it does not name",
        "a field the target titles do not name",
        "a boolean as text",
        "a number as text inside a list",
        "a field it does not name inside a list",
        "text for a list",
        "a fraction inside a list",
        "a size that is not a choice",
        "a number for a choice",
        "a number as a boolean",
    ],
)
async def test_refuses_a_value_of_another_type_without_converting_it(
    someone: Someone,
    migrated_database_url: str,
    path: str,
    body: dict[str, Any],
    loc: list[str | int],
    kind: str,
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.put(path, json=body, headers=someone.headers)

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert (error["type"], error["loc"]) == (kind, loc)
    assert someone.stored() == []


@pytest.mark.parametrize("section", SECTIONS.values(), ids=SECTIONS.keys())
async def test_refuses_each_section_without_a_session_token_before_the_database(
    section: Section, closed_port: int
) -> None:
    unreachable = f"postgresql://job_board:s3cret@127.0.0.1:{closed_port}/job_board"
    async with client_for(unreachable) as client:
        response = await client.put(section.path, json=section.sent)

    assert response.status_code == 401
    assert response.content == REFUSED_BODY


def test_the_description_says_every_section_route_needs_a_bearer_token() -> None:
    paths = create_app(make_settings()).openapi()["paths"]

    for section in SECTIONS.values():
        save = paths[section.path]["put"]
        assert save["security"] == [{"HTTPBearer": []}], section.path
        assert set(save["responses"]) == {"200", "401", "409", "422"}, section.path
