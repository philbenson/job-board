"""Who is scored: whoever has a title to look for and a key that works.

A batch that stops is one person's alone: the others get theirs.
"""

import pytest
from canned_anthropic import canned_anthropic, rating
from planted_batches import RULE, SERVICE_KEY, WHOLE_PROFILE, add_person, add_posting
from planted_batches import engine as engine
from scripted_ratings import GOOD, Fake, real, run
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from job_board.database import make_sessionmaker
from job_board.scoring.batch import BatchResult, score_everyone
from job_board.scoring.people import candidate, eligible_people


async def test_scores_only_people_with_a_working_key_and_a_title(engine: AsyncEngine) -> None:
    first = await add_person(engine)
    await add_person(engine, key="")  # no key
    for failure in ("rejected", "not-permitted", "no-credit"):
        await add_person(engine, failure=failure)
    await add_person(engine, None)  # no profile row
    await add_person(engine, {})  # a profile with no titles key
    await add_person(engine, {"target_titles": []})
    await add_person(engine, {**WHOLE_PROFILE, "target_titles": []})  # all else, but no titles
    second = await add_person(engine, {"target_titles": ["Engineer"], "other": 1})
    async with make_sessionmaker(engine)() as session:
        assert await eligible_people(session) == [first, second]


async def test_scores_a_person_whose_section_holds_a_key_this_code_does_not_name(
    engine: AsyncEngine,
) -> None:
    # A section saved by newer code may hold a key this code does not know. The
    # rest of the section is still read and sent, and that key is not.
    pay = {"floor_usd": 90000, "ask_usd": 120000, "currency": "USD"}
    person = await add_person(engine, {"target_titles": ["Engineer"], "pay": pay})
    async with make_sessionmaker(engine)() as session:
        assert await eligible_people(session) == [person]
    await add_posting(engine)
    with canned_anthropic(rating(3, "A partial match.")) as server:
        assert (await run(engine, person, real(server.url))).rated == 1
    [block] = server.received[0].body["system"]
    assert "What they ask for: $120,000" in block["text"]
    # The instructions have the word too; the profile is what must not.
    _, profile = block["text"].split("\n<profile>\n")
    assert "currency" not in profile.lower()


async def test_keeps_the_persons_profile_out_of_the_candidates_repr(engine: AsyncEngine) -> None:
    person = await add_person(engine, WHOLE_PROFILE)
    async with make_sessionmaker(engine)() as session:
        found = await candidate(session, person)
    assert found is not None
    assert found.profile.own_rules is not None and found.profile.own_rules.rules == [RULE]
    assert RULE not in repr(found)
    assert "Staff Engineer" not in repr(found)


async def test_scores_everyone_who_qualifies_in_order_of_id(engine: AsyncEngine) -> None:
    people = [await add_person(engine) for _ in range(3)]
    await add_person(engine, {})
    await add_posting(engine)
    fake = Fake(GOOD)
    results = await score_everyone(
        engine, make_sessionmaker(engine), service_key=SERVICE_KEY, model_factory=fake
    )
    assert [result.person_id for result in results] == people
    assert all(result.end == "finished" and result.rated == 1 for result in results)


async def test_a_connection_the_database_refuses_stops_that_person_alone(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    people = [await add_person(engine) for _ in range(3)]
    await add_posting(engine)
    connect, asked = AsyncEngine.connect, iter(range(3))

    def second_refused(self: AsyncEngine) -> AsyncConnection:
        if next(asked) == 1:
            raise OperationalError("too many connections", None, Exception())
        return connect(self)

    monkeypatch.setattr(AsyncEngine, "connect", second_refused)
    results = await score_everyone(
        engine, make_sessionmaker(engine), service_key=SERVICE_KEY, model_factory=Fake(GOOD)
    )
    assert results == [
        BatchResult(people[0], 1, 0, "finished"),
        BatchResult(people[1], 0, 0, "stopped", "unexpected: OperationalError"),
        BatchResult(people[2], 1, 0, "finished"),
    ]
