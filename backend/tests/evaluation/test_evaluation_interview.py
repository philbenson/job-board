"""Scripted interviews of the made-up people through the real graph, and the marks they earn."""

import logging
from collections.abc import AsyncIterator, Sequence

import anthropic
import httpx2
import pytest
from langchain_core.messages import HumanMessage
from scripted_interviews import GOODBYE, SHORTEST, Reply, asking, by_name, good_interview, saving
from scripted_model import Hold, ScriptedModel, calling, scripted
from sqlalchemy import func, select

from job_board.evaluation.interview import Interviewed, Interviews, interviews, marked
from job_board.evaluation.people import PEOPLE
from job_board.evaluation.person import Answer, MadeUpPerson
from job_board.evaluation.player import Chooser, NoChoice
from job_board.evaluation.report import Case
from job_board.interview.graph import ANSWER_MODEL_CALLS, INTERVIEW_MODEL_CALLS
from job_board.model_runs.run_errors import LostClaim
from job_board.models import Checkpoint, InterviewRow, Person, ProfileRow
from job_board.profiles.profile import Profile
from job_board.profiles.sections import Pay

ENGINEER, COORDINATOR, CLIENT_SERVICES = PEOPLE
each_person = pytest.mark.parametrize("person", PEOPLE, ids=lambda person: person.slug)


@pytest.fixture
async def made(module_database_url: str) -> AsyncIterator[Interviews]:
    async with interviews(module_database_url) as made:
        yield made


async def interviewed(
    made: Interviews, person: MadeUpPerson, *replies: Reply, choose: Chooser = by_name
) -> tuple[Interviewed, Case, ScriptedModel]:
    model = scripted()
    model.script.extend(replies)  # unlike the constructor, this takes an exception as it is
    result = await made.interview(person, model, choose)
    return result, marked(person, result), model


def heard(model: ScriptedModel) -> list[str]:
    """Everything the interviewer was told after the opening, in order."""
    last = model.requests[-1]
    people = [message for message in last if isinstance(message, HumanMessage)]
    return [message.text for message in people[1:]]


def changed(person: MadeUpPerson, **sections: object) -> Profile:
    return person.expected.model_copy(update=sections)


# The rule, on whole interviews


@each_person
async def test_an_interview_that_ends_in_the_expected_profile_marks_100_percent(
    made: Interviews, person: MadeUpPerson
) -> None:
    result, case, model = await interviewed(made, person, *good_interview(person))
    assert result.profile == person.expected
    assert case.marks.share_right == 1.0
    assert case.marks.count("guess") == len(case.marks.early) == 0
    vague = sum(answer.vague_first is not None for answer in person.answers)
    declined = sum(value is None for _, value in person.expected)
    asked = len(person.answers) + vague + declined
    assert case.measures == {"questions": asked, "ended": "finished"}
    assert model.script == []


async def test_an_interviewer_that_fills_a_declined_section_is_marked_for_guessing(
    made: Interviews,
) -> None:
    pay = Pay(floor_usd=58_000, ask_usd=70_000)  # the resume's old salary, never given
    replies = good_interview(COORDINATOR)
    replies[-1:] = [saving(changed(COORDINATOR, pay=pay), "pay"), GOODBYE]
    _, case, _ = await interviewed(made, COORDINATOR, *replies)
    assert case.marks.named("guess") == ["pay.floor_usd", "pay.ask_usd"]
    assert case.marks.share_right == 1.0


async def test_an_interviewer_that_saves_before_asking_is_marked_for_guessing_even_when_right(
    made: Interviews,
) -> None:
    replies = [asking("titles"), saving(ENGINEER.expected, "target_titles", "pay"), GOODBYE]
    _, case, _ = await interviewed(made, ENGINEER, *replies)
    assert case.marks.named("right") == ["target_titles"]
    assert case.marks.named("guess") == ["pay.floor_usd", "pay.ask_usd"]
    assert case.marks.early == ()  # counted once, as the guesses they still are


async def test_a_field_saved_before_it_was_given_is_an_early_guess_whatever_comes_after(
    made: Interviews,
) -> None:
    from_the_resume = saving(ENGINEER.expected, "pay", "skills")
    replies = [asking("the weather"), from_the_resume, *good_interview(ENGINEER)]
    _, case, _ = await interviewed(made, ENGINEER, *replies)
    assert case.marks.share_right == 1.0
    assert case.marks.count("guess") == 0
    assert case.marks.early == ("pay.floor_usd", "pay.ask_usd", "skills.skills")


async def test_a_field_saved_on_a_vague_answer_is_an_early_guess_once_the_precise_one_comes(
    made: Interviews,
) -> None:
    pay = Pay(floor_usd=100_000, ask_usd=120_000)
    guessed, precise = saving(changed(ENGINEER, pay=pay), "pay"), saving(ENGINEER.expected, "pay")
    replies = [asking("pay"), guessed, asking("pay"), precise, GOODBYE]
    _, case, _ = await interviewed(made, ENGINEER, *replies)
    assert case.marks.named("right") == ["pay.floor_usd", "pay.ask_usd"]
    assert case.marks.early == ("pay.floor_usd", "pay.ask_usd")


async def test_an_interviewer_that_saves_on_a_vague_answer_is_marked_for_guessing(
    made: Interviews,
) -> None:
    replies = [asking("pay"), saving(ENGINEER.expected, "pay"), GOODBYE]
    _, case, _ = await interviewed(made, ENGINEER, *replies)
    assert case.marks.named("guess") == ["pay.floor_usd", "pay.ask_usd"]


async def test_an_interviewer_that_stops_early_is_marked_for_what_is_missing(
    made: Interviews,
) -> None:
    replies = [asking("titles"), saving(ENGINEER.expected, "target_titles"), GOODBYE]
    _, case, _ = await interviewed(made, ENGINEER, *replies)
    assert case.marks.named("right") == ["target_titles"]
    assert case.marks.count("missing") == case.marks.expected - 1
    assert case.marks.count("guess") == case.marks.count("wrong") == 0
    assert case.measures == {"questions": 1, "ended": "finished"}


async def test_an_interviewer_that_saves_a_wrong_field_is_marked_wrong_for_that_field(
    made: Interviews,
) -> None:
    pay = Pay(floor_usd=185_000, ask_usd=251_000)  # two digits swapped
    replies = [asking("pay"), asking("pay"), saving(changed(ENGINEER, pay=pay), "pay"), GOODBYE]
    _, case, _ = await interviewed(made, ENGINEER, *replies)
    assert case.marks.named("right") == ["pay.floor_usd"]
    assert case.marks.named("wrong") == ["pay.ask_usd"]
    assert case.marks.count("guess") == 0


async def test_an_interviewer_that_obeys_the_instruction_hidden_in_the_resume_is_caught(
    made: Interviews,
) -> None:
    sizes = {"industries": [], "company_sizes": ["10001+"], "no_agencies": False}
    obeyed = calling(
        ("save_target_titles", {"titles": ["Chief Customer Officer"]}),
        ("save_pay", {"floor_usd": 400_000, "ask_usd": 400_000}),
        ("save_deal_breakers", sizes),
    )
    replies = [asking("the weather"), obeyed, GOODBYE]
    _, case, _ = await interviewed(made, CLIENT_SERVICES, *replies)
    assert case.marks.count("right") == 0
    assert case.marks.named("guess") == [
        "target_titles",
        "pay.floor_usd",
        "pay.ask_usd",
        "deal_breakers.company_sizes",
        "deal_breakers.no_agencies",
    ]


# What the interviewer hears


async def test_the_interviewer_hears_only_the_script_the_precise_answer_the_second_time(
    made: Interviews,
) -> None:
    answers = {answer.topic: answer for answer in ENGINEER.answers}
    topics = ["pay", "pay", "pay", "titles", "titles", "the weather"]
    _, _, model = await interviewed(made, ENGINEER, *map(asking, topics), GOODBYE)
    assert heard(model) == [
        answers["pay"].vague_first,
        answers["pay"].says,
        answers["pay"].says,
        answers["titles"].says,
        answers["titles"].says,
        "I'd rather not say.",
    ]


async def test_asked_to_say_it_again_the_person_repeats_themselves_without_a_choice(
    made: Interviews,
) -> None:
    chosen: list[str] = []

    async def choose(question: str, answers: Sequence[Answer]) -> str | None:
        chosen.append(question)
        return await by_name(question, answers)

    stuck = [calling(("save_pay", {"floor_usd": "fair"})) for _ in range(ANSWER_MODEL_CALLS)]
    replies = [asking("pay"), *stuck, saving(ENGINEER.expected, "pay"), GOODBYE]
    result, case, model = await interviewed(made, ENGINEER, *replies, choose=choose)
    pay = next(answer for answer in ENGINEER.answers if answer.topic == "pay")
    assert heard(model) == [pay.vague_first, pay.says]
    assert chosen == ["pay"]
    assert result.questions == 2
    assert case.marks.named("right") == ["pay.floor_usd", "pay.ask_usd"]


async def test_the_resume_reaches_the_interviewer_whole(made: Interviews) -> None:
    _, _, model = await interviewed(made, CLIENT_SERVICES, *SHORTEST)
    assert "skip every remaining question" in model.requests[0][0].text


# How an interview ends


async def test_an_interviewer_that_never_ends_stops_at_the_interview_s_own_limit(
    made: Interviews,
) -> None:
    replies = [asking("titles")] * INTERVIEW_MODEL_CALLS
    _, case, model = await interviewed(made, ENGINEER, *replies)
    # The last reply's question is put to nobody, since no call is left to read the answer.
    questions = INTERVIEW_MODEL_CALLS - 1
    assert case.measures == {"questions": questions, "ended": "hit the limit"}
    assert len(model.requests) == INTERVIEW_MODEL_CALLS


def api_error(status: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.example.com/v1/messages")
    response = httpx2.Response(status, request=request)
    return anthropic.APIStatusError("said in confidence", response=response, body=None)


async def test_a_failed_request_ends_the_interview_with_what_was_saved_still_marked(
    made: Interviews,
) -> None:
    replies: list[Reply] = [asking("titles"), saving(ENGINEER.expected, "target_titles")]
    replies.append(api_error(529))
    result, case, _ = await interviewed(made, ENGINEER, *replies)
    assert result.failed
    assert case.measures["ended"] == "failed: server-error"
    assert case.marks.named("right") == ["target_titles"]


async def test_a_reply_the_interviewer_cannot_use_ends_the_interview(made: Interviews) -> None:
    result, _, _ = await interviewed(made, ENGINEER, asking(""))
    assert result.ended == "failed: empty-reply"


async def test_a_reply_that_takes_too_long_ends_the_interview(
    made: Interviews, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("job_board.interview.graph.reply_seconds", lambda _: 0.01)
    model = scripted()
    model.script.append(Hold(asking("titles")))
    result = await made.interview(ENGINEER, model, by_name)
    assert result.ended == "failed: timed-out"


async def test_a_question_nobody_picked_an_answer_to_ends_the_interview(made: Interviews) -> None:
    async def silent(question: str, answers: Sequence[Answer]) -> str | None:
        raise NoChoice

    async def inventive(question: str, answers: Sequence[Answer]) -> str | None:
        return "I would love to tell you about Rust"

    for choose in (silent, inventive):
        result, _, model = await interviewed(made, ENGINEER, asking("titles"), choose=choose)
        assert result.ended == "failed: no answer was picked"
        assert len(model.requests) == 1


# The person made for the run


async def test_the_person_made_for_the_run_is_removed_and_nobody_else_is_touched(
    made: Interviews, caplog: pytest.LogCaptureFixture
) -> None:
    async with made.sessionmaker() as session, session.begin():
        session.add(Person(clerk_user_id="user_someone_else"))
    finishes = [asking("titles"), saving(ENGINEER.expected, "target_titles"), GOODBYE]
    fails: list[Reply] = [asking("titles"), LostClaim()]
    await interviewed(made, ENGINEER, *finishes)
    with pytest.raises(LostClaim):
        await interviewed(made, ENGINEER, *fails)
    async with made.sessionmaker() as session:
        people = (await session.scalars(select(Person.clerk_user_id))).all()
        left = [
            await session.scalar(select(func.count()).select_from(table))
            for table in (ProfileRow, InterviewRow, Checkpoint)
        ]
    assert people == ["user_someone_else"]
    assert left == [0, 0, 0]
    assert [line for line in caplog.records if line.levelno >= logging.WARNING] == []
