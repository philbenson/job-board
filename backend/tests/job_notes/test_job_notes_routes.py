"""The request that reads what a person keeps beside a job, and the one that writes it."""

import asyncio
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from planted_leads import Planted, Reader, client_for
from sqlalchemy import text
from table_rows import run
from waiting_sessions import another_connection, until_waiting

from job_board.job_notes.note import (
    MAX_AGENCY_LENGTH,
    MAX_FURTHER_LINKS,
    MAX_NAME_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_QUESTION_LENGTH,
    MAX_QUESTIONS,
    MAX_TECHNOLOGIES_LENGTH,
    MAX_WEIGHING_LENGTH,
)
from job_board.text.web_address import MAX_ADDRESS_LENGTH
from job_board.web.recognized_refusals import NO_SUCH_LEAD
from job_board.web.unreadable_stored_data import Unreadable

RATING = {
    "score": 4.1,
    "given_by": 1_200,
    "whose": "Workplace Reviews",
    "url": "https://reviews.example.com/quillfeather",
}
FORM = {
    "questions": ["Why a harbour?", "What have you repaired?"],
    "written_answers": 2,
    "long_answers": 1,
    "read_on": "2026-10-03",
}
A_LINK = {"name": "The harbour's own page", "url": "https://harbour.example.com/?a=b#c"}
NOTHING: dict[str, Any] = {
    "note": None,
    "own_fit": None,
    "still_weighing": None,
    "pay_to_ask": None,
    "pay_asked": None,
    "posted_pay_low": None,
    "posted_pay_high": None,
    "office_days": None,
    "must_move": None,
    "agency": None,
    "technologies": None,
    "workplace_rating": None,
    "application_form": None,
    "further_links": None,
}
EVERYTHING: dict[str, Any] = {
    "note": "Ask about the tide.\n\n\tAnd the crane.",
    "own_fit": 4,
    "still_weighing": "Waiting to hear about the move.",
    "pay_to_ask": 175_000,
    "pay_asked": 170_000,
    "posted_pay_low": 150_000,
    "posted_pay_high": 180_000,
    "office_days": 3,
    "must_move": False,
    "agency": "Saltmarsh Search",
    "technologies": "Go, PostgreSQL",
    "workplace_rating": RATING,
    "application_form": FORM,
    "further_links": [A_LINK],
}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


def a_lead(planted: Planted, reader: Reader, **posting: Any) -> int:
    made = planted.posting(**posting)
    planted.score(reader, made)
    return made


async def read(client: httpx.AsyncClient, reader: Reader, posting: int) -> httpx.Response:
    return await client.get(f"/leads/{posting}/note", headers=reader.headers)


async def write(
    client: httpx.AsyncClient, reader: Reader, posting: int, **said: Any
) -> httpx.Response:
    """What is not said is said to be nothing."""
    return await client.put(
        f"/leads/{posting}/note", json={**NOTHING, **said}, headers=reader.headers
    )


async def kept(client: httpx.AsyncClient, reader: Reader, posting: int) -> dict[str, Any]:
    """All that is filled of it."""
    answer = await read(client, reader, posting)
    assert answer.status_code == 200, answer.text
    return {name: said for name, said in answer.json().items() if said != NOTHING[name]}


def rows(planted: Planted, reader: Reader) -> list[int]:
    """The postings that the person's notes are on, the first made first."""
    found = run(
        planted.database_url,
        "SELECT posting_id FROM job_notes WHERE person_id = :person ORDER BY id",
        person=reader.id,
    )
    return [row.posting_id for row in found]


async def test_all_that_is_kept_beside_a_job_is_read_as_it_was_written(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        before = await read(client, reader, lead)
        written = await write(client, reader, lead, **EVERYTHING)
        after = await read(client, reader, lead)
    assert (before.status_code, before.json()) == (200, NOTHING)
    assert (written.status_code, written.json()) == (200, EVERYTHING)
    assert (after.status_code, after.json()) == (200, EVERYTHING)


async def test_each_write_takes_the_place_of_all_there_was(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        await write(client, reader, lead, **EVERYTHING)
        await write(client, reader, lead, own_fit=2)
        assert await kept(client, reader, lead) == {"own_fit": 2}


async def test_what_is_left_out_is_refused_and_not_emptied(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        await write(client, reader, lead, note="Ask about the tide.")
        for name in NOTHING:
            without = {other: said for other, said in NOTHING.items() if other != name}
            answer = await client.put(f"/leads/{lead}/note", json=without, headers=reader.headers)
            assert answer.status_code == 422, name
        assert await kept(client, reader, lead) == {"note": "Ask about the tide."}


NOTHING_SAID: dict[str, dict[str, Any]] = {
    "all of it null": {},
    "blank texts": {
        "note": " \n\t\u200b",
        "still_weighing": "",
        "agency": "  ",
        "technologies": "\u200b",
    },
    "no links": {"further_links": []},
    "a form of which nothing is said": {
        "application_form": {
            "questions": [],
            "written_answers": None,
            "long_answers": None,
            "read_on": None,
        }
    },
}


@pytest.mark.parametrize("said", NOTHING_SAID.values(), ids=NOTHING_SAID)
async def test_a_note_with_nothing_left_in_it_is_no_row(
    planted: Planted, said: dict[str, Any]
) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        never = await write(client, reader, lead, **said)
        assert (never.status_code, never.json()) == (200, NOTHING)
        assert rows(planted, reader) == []
        await write(client, reader, lead, **EVERYTHING)
        assert rows(planted, reader) == [lead]
        assert (await write(client, reader, lead, **said)).json() == NOTHING
        assert rows(planted, reader) == []


@pytest.mark.parametrize("said", [{"must_move": False}, {"own_fit": 1}])
async def test_a_no_and_the_lowest_fit_are_something(
    planted: Planted, said: dict[str, Any]
) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        await write(client, reader, lead, **said)
        assert await kept(client, reader, lead) == said


async def test_each_text_is_kept_as_every_other_that_people_write(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        await write(
            client,
            reader,
            lead,
            note="  Cafe\u0301 by the pier.\r\nAsk\rthere.\n ",
            agency=" Saltmarsh\u200b ",
            further_links=[A_LINK, {**A_LINK, "name": "Again"}],
        )
        assert await kept(client, reader, lead) == {
            "note": "Caf\u00e9 by the pier.\nAsk\nthere.",
            "agency": "Saltmarsh",
            "further_links": [A_LINK],
        }


@pytest.mark.parametrize("letter", ["a", "\u6e2f"], ids=["one byte each", "three bytes each"])
async def test_as_much_as_a_note_may_hold_is_kept_whole(planted: Planted, letter: str) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)

    def full(length: int, number: int = 10) -> str:
        """A text of ``length`` letters. It opens with ``number``, so that no two need be alike."""
        return f"{number}".ljust(length, letter)

    def address(number: int) -> str:
        return f"https://example.com/{number}".ljust(MAX_ADDRESS_LENGTH, "a")

    most = {
        "note": full(MAX_NOTE_LENGTH),
        "still_weighing": full(MAX_WEIGHING_LENGTH),
        "technologies": full(MAX_TECHNOLOGIES_LENGTH),
        "agency": full(MAX_AGENCY_LENGTH),
        "workplace_rating": {**RATING, "whose": full(MAX_NAME_LENGTH), "url": address(10)},
        "application_form": {
            **FORM,
            "questions": [full(MAX_QUESTION_LENGTH, 10 + n) for n in range(MAX_QUESTIONS)],
        },
        "further_links": [
            {"name": full(MAX_NAME_LENGTH), "url": address(10 + n)}
            for n in range(MAX_FURTHER_LINKS)
        ],
    }
    async with client_for(planted.database_url) as client:
        written = await write(client, reader, lead, **most)
        assert written.status_code == 200, written.text
        assert await kept(client, reader, lead) == most


SECRET = "s3cret-token"
WRONG: dict[str, tuple[dict[str, Any], str]] = {
    "long note": ({"note": "a" * 10_001}, "A note can be at most 10000 characters"),
    "long reason": ({"still_weighing": "a" * 501}, "A reason can be at most 500 characters"),
    "long agency": ({"agency": "a" * 301}, "An agency can be at most 300 characters"),
    "long technologies": (
        {"technologies": "a" * 501},
        "A list of technologies can be at most 500 characters",
    ),
    "no such fit": ({"own_fit": 6}, "less than or equal to 5"),
    "fit of nothing": ({"own_fit": 0}, "greater than or equal to 1"),
    "a fit that is a yes": ({"own_fit": True}, "valid integer"),
    "no pay": ({"pay_to_ask": 0}, "greater than or equal to 1"),
    "too much pay": ({"pay_asked": 10_000_001}, "less than or equal to 10000000"),
    "posted pay the wrong way round": (
        {"posted_pay_low": 180_000, "posted_pay_high": 150_000},
        "The low end of the posted pay cannot be above the high end",
    ),
    "six days": ({"office_days": 6}, "less than or equal to 5"),
    "rating past five": (
        {"workplace_rating": {**RATING, "score": 5.1}},
        "less than or equal to 5",
    ),
    "rating of no score": ({"workplace_rating": {**RATING, "score": None}}, "valid number"),
    "rating at no address": (
        {"workplace_rating": {**RATING, "url": f"javascript:{SECRET}"}},
        "An address must be a web address",
    ),
    "more long answers than answers": (
        {"application_form": {**FORM, "long_answers": 3}},
        "There cannot be more long answers than answers",
    ),
    "a form read in time to come": (
        {"application_form": {**FORM, "read_on": "2099-01-01"}},
        "The day cannot be after today",
    ),
    "a blank question": (
        {"application_form": {**FORM, "questions": [" "]}},
        "A question cannot be blank",
    ),
    "too many questions": (
        {
            "application_form": {
                **FORM,
                "questions": [f"Question {number}?" for number in range(MAX_QUESTIONS + 1)],
            }
        },
        f"You can list at most {MAX_QUESTIONS} questions",
    ),
    "too many links": (
        {
            "further_links": [
                {"name": "One", "url": f"https://example.com/{number}"} for number in range(11)
            ]
        },
        "You can list at most 10 links",
    ),
    "a link with no name": ({"further_links": [{**A_LINK, "name": ""}]}, "A name cannot be blank"),
    "a link to no page": (
        {"further_links": [{**A_LINK, "url": f"ftp://example.com/{SECRET}"}]},
        "An address must be a web address",
    ),
    "a detail with no place": ({"colour": "blue"}, "Extra inputs are not permitted"),
}


@pytest.mark.parametrize(("said", "refusal"), WRONG.values(), ids=WRONG)
async def test_what_is_wrong_is_refused_and_an_address_is_not_repeated(
    planted: Planted, said: dict[str, Any], refusal: str, caplog: pytest.LogCaptureFixture
) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        answer = await write(client, reader, lead, **said)
    assert answer.status_code == 422
    assert refusal in answer.text
    assert SECRET not in answer.text + caplog.text
    assert rows(planted, reader) == []


async def test_what_is_stored_is_held_to_the_same_rules_and_never_quoted(planted: Planted) -> None:
    """A later version could store what this one refuses, and the page makes links of these."""
    reader = planted.person()
    lead = a_lead(planted, reader)
    links = json.dumps([{"name": "One", "url": f"javascript:{SECRET}"}])
    planted.note(reader, lead, further_links=links)
    async with client_for(planted.database_url) as client:
        with pytest.raises(Unreadable, match=r"further_links\.0\.url") as refused:
            await read(client, reader, lead)
    assert SECRET not in str(refused.value)


async def test_a_note_covers_the_job_on_every_board_for_its_own_person(planted: Planted) -> None:
    reader, someone = planted.person(), planted.person()
    lead = a_lead(planted, reader)
    planted.score(someone, lead)
    twin = planted.posting(source="lever")
    async with client_for(planted.database_url) as client:
        await write(client, reader, twin, note="Ask about the tide.")
        assert await kept(client, reader, lead) == {"note": "Ask about the tide."}
        assert await kept(client, someone, lead) == {}
        # The edit changes the one there is, and makes no second one.
        await write(client, reader, lead, note="They told me.")
        assert await kept(client, reader, twin) == {"note": "They told me."}
    assert rows(planted, reader) == [twin]
    assert rows(planted, someone) == []


async def test_of_two_notes_on_a_job_the_postings_own_answers_or_else_the_first_made(
    planted: Planted,
) -> None:
    """Two come to stand on one job when a board, or the person, corrects the words of one."""
    reader = planted.person()
    first = a_lead(planted, reader, title="Tide Engineer")
    second = a_lead(planted, reader, source="lever")
    third = a_lead(planted, reader, source="ashby")
    async with client_for(planted.database_url) as client:
        await write(client, reader, first, note="The first.")
        await write(client, reader, second, note="The second.")
        planted.change(first, title="Staff Engineer")
        said = [(await kept(client, reader, one))["note"] for one in (first, second, third)]
        assert said == ["The first.", "The second.", "The first."]

        await write(client, reader, second, note="Changed.")
        assert await kept(client, reader, first) == {"note": "The first."}
        # The one that is emptied goes alone, and the answer says what is there after it.
        emptied = await write(client, reader, second)
        assert emptied.json()["note"] == "The first."
    assert rows(planted, reader) == [first]


async def test_a_note_can_be_read_and_corrected_once_nothing_else_makes_the_job_theirs(
    planted: Planted,
) -> None:
    """As a mark can be taken back then."""
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        await write(client, reader, lead, note="Ask about the tide.")
        run(planted.database_url, "DELETE FROM scores WHERE person_id = :id", id=reader.id)
        assert await kept(client, reader, lead) == {"note": "Ask about the tide."}
        assert (await write(client, reader, lead)).json() == NOTHING
        answers = [await read(client, reader, lead), await write(client, reader, lead, own_fit=3)]
    assert {answer.status_code for answer in answers} == {404}
    assert rows(planted, reader) == []


async def test_a_job_that_is_not_theirs_answers_as_one_that_is_not_there(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    unrated, theirs = planted.posting(title="Unrated"), planted.posting(owner=someone)
    async with client_for(planted.database_url) as client:
        for posting in (unrated, theirs, 2**62):
            for answer in (
                await read(client, reader, posting),
                await write(client, reader, posting, **EVERYTHING),
                await write(client, reader, posting),
            ):
                assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_LEAD})
    assert rows(planted, reader) == []


async def test_a_job_that_a_person_added_has_a_note_that_goes_with_it(planted: Planted) -> None:
    reader = planted.person()
    own = planted.posting(owner=reader)
    async with client_for(planted.database_url) as client:
        await write(client, reader, own, note="Ask about the tide.")
        assert await kept(client, reader, own) == {"note": "Ask about the tide."}
        gone = await client.delete(f"/own-jobs/{own}", headers=reader.headers)
        assert gone.status_code == 204
    assert rows(planted, reader) == []


async def test_two_that_are_written_at_once_end_as_one_after_the_other(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        with another_connection(planted.database_url) as other:
            other.execute(
                text("SELECT 1 FROM people WHERE id = :person FOR NO KEY UPDATE"),
                {"person": reader.id},
            )
            other.execute(
                text("INSERT INTO job_notes (person_id, posting_id, note) VALUES (:p, :j, 'One.')"),
                {"p": reader.id, "j": lead},
            )
            writing = asyncio.create_task(write(client, reader, lead, note="Two."))
            await until_waiting(planted.database_url, other)
            other.commit()
            answer = await writing
    assert (answer.status_code, answer.json()["note"]) == (200, "Two.")
    assert rows(planted, reader) == [lead]


async def test_nobody_reads_or_writes_a_note_without_signing_in(planted: Planted) -> None:
    lead = planted.posting()
    async with client_for(planted.database_url) as client:
        answers = [
            await client.get(f"/leads/{lead}/note"),
            await client.put(f"/leads/{lead}/note", json=EVERYTHING),
        ]
    assert {answer.status_code for answer in answers} == {401}
