"""The interview graph, through a scripted model, against the saver on this run's database.

Each test has a person of its own, with an interview row holding a live
claim, removed after with every step the saver kept of it.
"""

import asyncio
import secrets
import uuid
from contextlib import nullcontext
from typing import Any

import pytest
from canned_anthropic import Reply, canned_anthropic, message
from driven_interviews import (
    FIRST_QUESTION,
    GAPS,
    RESUME,
    Interviewee,
    Run,
    document_of,
    dumped,
    script,
    with_an_unread_call,
)
from driven_interviews import engine as engine
from driven_interviews import graph as graph
from driven_interviews import interview as interview
from driven_interviews import pool as pool
from driven_interviews import sessionmaker as sessionmaker
from driven_interviews import someone as someone
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from scripted_model import Hold, calling
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from usage_rows import METADATA, counted_for, of_calls, reporting
from with_anthropic import anthropic_interviewer, system_message

from job_board.interview import graph as interview_graph
from job_board.interview.claims import renew_claim
from job_board.interview.graph import (
    ANSWER_MODEL_CALLS,
    INTERVIEW_MODEL_CALLS,
    NOT_ENDED,
    NOT_ENDED_BEFORE_AN_ANSWER,
    Context,
    InterviewGraph,
    profile_json,
    start_input,
)
from job_board.interview.prompt import (
    ANSWER_UNREAD,
    LIMIT_REACHED,
    NO_FIRST_QUESTION,
    SAVED_SO_FAR,
    SAY_IT_AGAIN,
    is_notice,
)
from job_board.interview.tools import FINISH
from job_board.model_runs.run_errors import EmptyReply, LostClaim, ModelDeclined, ReplyCutOff
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.anthropic import MODEL as INTERVIEW_MODEL

# Asking and answering


async def test_a_start_sends_the_resume_and_the_profile_and_waits_on_the_first_question(
    interview: Run,
) -> None:
    script(interview, AIMessage(FIRST_QUESTION))
    await interview.start()

    assert await interview.question() == FIRST_QUESTION
    [request] = interview.model.requests
    system, opening = request
    assert dumped([system]) == dumped([system_message(RESUME)])
    assert RESUME in system.text
    assert isinstance(opening, HumanMessage)
    shown = await profile_json(interview.sessionmaker, interview.who.person_id)
    assert opening.content[0] == {"type": "text", "text": f"<profile>\n{shown}\n</profile>"}
    snapshot = await interview.snapshot()
    assert snapshot.values["model_calls"] == 1
    assert snapshot.values["ended"] is None


async def test_an_answer_arrives_once_as_the_first_block_of_the_next_request(
    interview: Run,
) -> None:
    script(interview, AIMessage(FIRST_QUESTION), AIMessage("And the pay you are after?"))
    await interview.start()
    await interview.answer("Staff engineer, or platform lead.")

    # The ask node ran again from its first line when the answer came, and
    # added the answer once, with no second call to the model.
    assert len(interview.model.requests) == 2
    answer = interview.model.requests[1][-1]
    assert isinstance(answer, HumanMessage)
    assert answer.content == [{"type": "text", "text": "Staff engineer, or platform lead."}]
    people = [
        message for message in await interview.messages() if isinstance(message, HumanMessage)
    ]
    assert len(people) == 2  # the opening message and the one answer
    assert await interview.question() == "And the pay you are after?"


# Limits and endings


def test_the_limits_are_the_ones_the_pages_state() -> None:
    assert INTERVIEW_MODEL_CALLS == 60  # for each section, a save with a correction or two
    assert ANSWER_MODEL_CALLS == 4  # a save, a correction and the next question, and one to spare


def four_saves(text: str = "") -> list[AIMessage]:
    """Four replies that each save another section, ``text`` said beside the last."""
    return [
        calling(("save_gaps", GAPS)),
        calling(("save_own_rules", {"rules": ["No ads."]})),
        calling(("save_target_titles", {"titles": ["Staff Engineer"]})),
        calling(("save_pay", {"floor_usd": 120_000, "ask_usd": 150_000}), text=text),
    ]


def refused_save(text: str = "") -> AIMessage:
    return calling(("save_pay", {"floor_usd": "fair"}), text=text)


async def test_four_saves_in_a_row_wait_on_the_question_the_last_one_asked(interview: Run) -> None:
    question = "Saved all four. Which companies do you watch?"
    script(interview, AIMessage(FIRST_QUESTION), *four_saves(question))
    await interview.start()
    await interview.answer("Without Kubernetes, no ads, 120,000 and no on-call.")

    assert len(interview.model.requests) == 1 + ANSWER_MODEL_CALLS
    assert await interview.question() == question
    assert not any(is_notice(message) for message in await interview.messages())

    script(interview, AIMessage("Thanks. And your skills?"))
    await interview.answer("Example Corp.")
    assert await interview.question() == "Thanks. And your skills?"


@pytest.mark.parametrize(
    ("replies", "line"),
    [
        (four_saves(), SAVED_SO_FAR),
        (four_saves("Saved your pay."), SAVED_SO_FAR),
        # A question said beside a refused save rests on a save that never was.
        ([*four_saves()[:3], refused_save("Saved your pay. Your skills?")], SAVED_SO_FAR),
        ([refused_save() for _ in range(ANSWER_MODEL_CALLS)], SAY_IT_AGAIN),
    ],
    ids=["four good saves", "no question beside them", "the last refused", "all refused"],
)
async def test_four_calls_without_a_question_say_what_became_of_the_answer_and_wait(
    interview: Run, replies: list[AIMessage], line: str
) -> None:
    script(interview, AIMessage(FIRST_QUESTION), *replies)
    await interview.start()
    await interview.answer("Without Kubernetes, no ads, 120,000 and no on-call.")

    assert len(interview.model.requests) == 1 + ANSWER_MODEL_CALLS
    [*_, last] = await interview.messages()
    assert is_notice(last)
    assert await interview.question() == last.text == line

    script(interview, AIMessage("Thanks. Your pay?"))
    await interview.answer("Go on.")
    assert await interview.question() == "Thanks. Your pay?"


async def test_a_save_of_an_earlier_answer_is_not_said_to_be_of_this_one(interview: Run) -> None:
    script(
        interview,
        AIMessage(FIRST_QUESTION),
        calling(("save_gaps", GAPS)),
        AIMessage("Saved your gaps. What pay?"),
        *(refused_save() for _ in range(ANSWER_MODEL_CALLS)),
    )
    await interview.start()
    await interview.answer("Without Kubernetes.")
    await interview.answer("A fair one.")
    assert await interview.question() == SAY_IT_AGAIN


async def test_four_calls_before_any_answer_ask_the_first_question_in_the_services_words(
    interview: Run,
) -> None:
    script(interview, *four_saves())
    await interview.start()

    assert len(interview.model.requests) == ANSWER_MODEL_CALLS
    [*_, last] = await interview.messages()
    assert is_notice(last)
    assert await interview.question() == last.text == NO_FIRST_QUESTION


@pytest.mark.parametrize(
    "replies",
    [
        [AIMessage("Noted. What about being on call?")],
        [calling(("save_gaps", GAPS), text="Saved your gaps. What about being on call?")],
        [calling(("save_gaps", GAPS), text="Saved your gaps. Your pay?"), AIMessage("")],
    ],
    ids=["a question", "a question beside a save", "nothing after a question beside a save"],
)
async def test_the_last_call_stops_the_interview_and_waits_for_no_answer(
    interview: Run, monkeypatch: pytest.MonkeyPatch, replies: list[AIMessage]
) -> None:
    """An answer to its question would be read by nobody."""
    monkeypatch.setattr(interview_graph, "INTERVIEW_MODEL_CALLS", 1 + len(replies))
    script(interview, AIMessage(FIRST_QUESTION), *replies)
    await interview.start()
    await interview.answer("Without Kubernetes.")

    snapshot = await interview.snapshot()
    assert (snapshot.next, snapshot.values["ended"]) == ((), "stopped")
    assert snapshot.values["model_calls"] == 1 + len(replies)
    [*_, last] = snapshot.values["messages"]
    assert (is_notice(last), last.text) == (True, LIMIT_REACHED)
    assert len(interview.model.requests) == 1 + len(replies)


async def test_an_answer_that_comes_with_no_call_left_is_said_to_be_unused(
    interview: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reply that could not be kept may use up the last call, its answer still unread."""
    script(interview, AIMessage(FIRST_QUESTION))
    await interview.start()
    monkeypatch.setattr(interview_graph, "INTERVIEW_MODEL_CALLS", 1)
    await interview.answer("Without Kubernetes.")

    snapshot = await interview.snapshot()
    assert (snapshot.next, snapshot.values["ended"]) == ((), "stopped")
    [*_, last] = snapshot.values["messages"]
    assert (is_notice(last), last.text) == (True, ANSWER_UNREAD)
    assert len(interview.model.requests) == 1


async def test_the_interview_stops_after_its_last_model_call(interview: Run) -> None:
    rounds = INTERVIEW_MODEL_CALLS // ANSWER_MODEL_CALLS
    for _ in range(INTERVIEW_MODEL_CALLS):
        script(interview, calling(("save_gaps", GAPS)))
    await interview.start()
    for _ in range(rounds - 1):
        await interview.answer("Without Kubernetes.")

    snapshot = await interview.snapshot()
    assert len(interview.model.requests) == INTERVIEW_MODEL_CALLS
    assert snapshot.next == ()
    assert snapshot.values["ended"] == "stopped"
    assert snapshot.values["model_calls"] == INTERVIEW_MODEL_CALLS
    [*_, last] = snapshot.values["messages"]
    assert is_notice(last)
    assert last.text == LIMIT_REACHED


async def test_finishing_ends_the_interview_finished(interview: Run) -> None:
    goodbye = calling((FINISH, {}), text="Thank you, that is everything.")
    script(interview, AIMessage(FIRST_QUESTION), goodbye)
    await interview.start()
    await interview.answer("Nothing more, thank you.")

    snapshot = await interview.snapshot()
    assert snapshot.next == ()
    assert snapshot.values["ended"] == "finished"
    assert len(interview.model.requests) == 2


async def test_an_end_before_the_person_has_answered_is_refused_and_the_model_asks(
    interview: Run,
) -> None:
    """An interview that ended with no question could only be deleted and started again."""
    script(
        interview,
        calling((FINISH, {}), text="Goodbye."),
        AIMessage(FIRST_QUESTION),
    )
    await interview.start()

    heard = interview.model.requests[1][-1]
    assert isinstance(heard, ToolMessage)
    assert (heard.status, heard.text) == ("error", NOT_ENDED_BEFORE_AN_ANSWER)
    assert (await interview.snapshot()).values["ended"] is None
    assert await interview.question() == FIRST_QUESTION


async def test_a_reply_that_ends_beside_a_refused_save_goes_on_until_the_save_is_kept(
    interview: Run, engine: AsyncEngine
) -> None:
    """The model said goodbye before it heard that the save was refused."""
    pay = {"floor_usd": 120_000, "ask_usd": 150_000}
    goodbye = "Saved your pay. Goodbye."
    script(
        interview,
        AIMessage("What pay are you after?"),
        calling((FINISH, {}), ("save_pay", {**pay, "floor_usd": "120,000"}), text=goodbye),
        calling(("save_pay", pay), (FINISH, {}), text=goodbye),
    )
    await interview.start()
    await interview.answer("At least 120,000, and 150,000 to ask for.")

    *_, save, ending = interview.model.requests[2]
    assert isinstance(ending, ToolMessage) and isinstance(save, ToolMessage)
    assert (ending.name, ending.status, ending.text) == (FINISH, "error", NOT_ENDED)
    assert (save.name, save.status) == ("save_pay", "error")
    snapshot = await interview.snapshot()
    assert (snapshot.next, snapshot.values["ended"]) == ((), "finished")
    assert await document_of(engine, interview.who.person_id) == {"pay": pay}


async def test_a_reply_that_ends_beside_a_call_that_was_not_whole_goes_on(interview: Run) -> None:
    script(
        interview,
        AIMessage(FIRST_QUESTION),
        with_an_unread_call(calling((FINISH, {}), text="Goodbye."), "save_pay"),
        AIMessage("Your pay, once more?"),
    )
    await interview.start()
    await interview.answer("At least 120,000.")

    assert await interview.question() == "Your pay, once more?"
    assert (await interview.snapshot()).values["ended"] is None


CUT_OFF_SAVE = calling(("save_gaps", GAPS), text="Saving")
CUT_OFF_SAVE.response_metadata = {"stop_reason": "max_tokens"}
ONLY_UNREAD = with_an_unread_call(AIMessage("Noted. What pay?"), "save_gaps")
# A reply the model stopped by declining, part way through a save.
DECLINED_SAVE = calling(("save_target_titles", {"titles": ["Staff"]}), text="Saving")
DECLINED_SAVE.response_metadata = {"stop_reason": "refusal"}


@pytest.mark.parametrize(
    ("reply", "raised"),
    [
        pytest.param(CUT_OFF_SAVE, ReplyCutOff, id="cut-off"),
        pytest.param(ONLY_UNREAD, ReplyCutOff, id="only a call that was not whole"),
        pytest.param(DECLINED_SAVE, ModelDeclined, id="declined"),
        pytest.param(AIMessage(""), EmptyReply, id="empty"),
        pytest.param(AIMessage([{"type": "text", "text": "  \n"}]), EmptyReply, id="blank"),
    ],
)
async def test_a_reply_cut_off_declined_or_empty_fails_and_keeps_and_saves_nothing(
    interview: Run, engine: AsyncEngine, reply: AIMessage, raised: type[Exception]
) -> None:
    script(interview, reply)
    with pytest.raises(raised):
        await interview.start()

    snapshot = await interview.snapshot()
    assert snapshot.next == ("interviewer",)
    assert [type(message) for message in snapshot.values["messages"]] == [HumanMessage]
    assert snapshot.values["model_calls"] == 0
    assert await document_of(engine, interview.who.person_id) is None


SAVED_AND_ASKED = "Saved your gaps. What pay are you after?"


async def test_an_empty_reply_after_a_save_that_asked_waits_on_that_question(
    interview: Run, engine: AsyncEngine
) -> None:
    script(
        interview,
        AIMessage(FIRST_QUESTION),
        calling(("save_gaps", GAPS), text=SAVED_AND_ASKED),
        AIMessage(""),  # the model had nothing to add after the save's result
        AIMessage("And your skills?"),
    )
    await interview.start()
    await interview.answer("Without Kubernetes.")

    assert await interview.question() == SAVED_AND_ASKED
    snapshot = await interview.snapshot()
    assert isinstance(snapshot.values["messages"][-1], ToolMessage)  # the empty reply is not kept
    # Counted as the call it was, toward the interview's and the answer's limits.
    assert (snapshot.values["model_calls"], snapshot.values["calls_since_answer"]) == (3, 2)
    assert (await document_of(engine, interview.who.person_id))["gaps"] == GAPS

    await interview.answer("150,000.")
    earlier, later = interview.model.requests[-2:]
    assert dumped(later[: len(earlier)]) == dumped(earlier)
    assert len(later) == len(earlier) + 1  # the answer, after the save's result
    assert await interview.question() == "And your skills?"


async def test_an_empty_reply_after_a_save_that_asked_nothing_fails_and_keeps_nothing(
    interview: Run,
) -> None:
    script(interview, AIMessage(FIRST_QUESTION), calling(("save_gaps", GAPS)), AIMessage(""))
    await interview.start()
    with pytest.raises(EmptyReply):
        await interview.answer("Without Kubernetes.")

    snapshot = await interview.snapshot()
    assert snapshot.next == ("interviewer",)
    assert isinstance(snapshot.values["messages"][-1], ToolMessage)
    assert snapshot.values["model_calls"] == 2


async def test_a_run_whose_claim_was_taken_stops_before_calling_the_model(
    interview: Run, engine: AsyncEngine
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE interviews SET run_id = :other WHERE person_id = :person"),
            {"other": str(uuid.uuid4()), "person": interview.who.person_id},
        )
    script(interview, AIMessage(FIRST_QUESTION))
    with pytest.raises(LostClaim):
        await interview.start()
    assert interview.model.requests == []


async def test_a_run_whose_claim_was_taken_while_the_model_answered_only_counts_the_reply(
    interview: Run, engine: AsyncEngine, migrated_database_url: str
) -> None:
    held = Hold(AIMessage(FIRST_QUESTION, usage_metadata=METADATA))
    script(interview, held)
    started = asyncio.create_task(interview.start())
    await held.reached.wait()
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE interviews SET run_id = :other WHERE person_id = :person"),
            {"other": str(uuid.uuid4()), "person": interview.who.person_id},
        )
    held.released.set()

    with pytest.raises(LostClaim):
        await started
    assert [type(message) for message in await interview.messages()] == [HumanMessage]
    assert await interview.question() is None
    assert counted_for(migrated_database_url, interview.who.person_id) == {
        ("interview", INTERVIEW_MODEL): of_calls(1)
    }


async def test_a_tool_step_run_again_after_its_claim_was_taken_over_saves_nothing(
    interview: Run, engine: AsyncEngine
) -> None:
    shown = await profile_json(interview.sessionmaker, interview.who.person_id)
    opened = start_input(RESUME, shown)
    saving = [*opened["messages"], calling(("save_gaps", GAPS))]
    await interview.graph.aupdate_state(
        interview.who.config, {**opened, "messages": saving}, as_node="interviewer"
    )
    assert (await interview.snapshot()).next == ("tools",)
    async with engine.begin() as connection:  # the claim went stale and was taken over
        await connection.execute(
            text("UPDATE interviews SET run_id = :other WHERE person_id = :person"),
            {"other": str(uuid.uuid4()), "person": interview.who.person_id},
        )

    with pytest.raises(LostClaim):
        await interview.graph.ainvoke(None, interview.who.config, context=interview.context)
    assert await document_of(engine, interview.who.person_id) is None
    assert interview.model.requests == []


async def test_a_tool_step_whose_interview_was_removed_under_a_stale_claim_saves_nothing(
    interview: Run, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown = await profile_json(interview.sessionmaker, interview.who.person_id)
    opened = start_input(RESUME, shown)
    saving = [*opened["messages"], calling(("save_gaps", GAPS))]
    await interview.graph.aupdate_state(
        interview.who.config, {**opened, "messages": saving}, as_node="interviewer"
    )

    async def removed_first(*arguments: Any) -> bool:
        # The person removed the interview while its quiet run's claim was
        # stale, and its saved steps with it; the run, waking, still holds them.
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM interviews WHERE person_id = :person"),
                {"person": interview.who.person_id},
            )
        return await renew_claim(*arguments)

    monkeypatch.setattr("job_board.interview.graph.renew_claim", removed_first)
    with pytest.raises(LostClaim):
        await interview.graph.ainvoke(None, interview.who.config, context=interview.context)
    assert await document_of(engine, interview.who.person_id) is None
    assert interview.model.requests == []


# What a reply came to


@pytest.mark.parametrize(
    ("reply", "raised"),
    [
        (message(FIRST_QUESTION), None),
        (message("Which ti", stop_reason="max_tokens"), ReplyCutOff),
        (message(None, stop_reason="refusal"), ModelDeclined),
        (message(None), EmptyReply),
    ],
    ids=["asks", "cut off", "declined", "empty"],
)
async def test_each_reply_of_the_real_client_is_counted_whatever_became_of_it(
    graph: InterviewGraph,
    someone: Interviewee,
    sessionmaker: async_sessionmaker[AsyncSession],
    migrated_database_url: str,
    reply: Reply,
    raised: type[Exception] | None,
) -> None:
    with canned_anthropic(reporting(reply)) as server:
        async with anthropic_interviewer(
            f"sk-ant-api03-{secrets.token_urlsafe(48)}", base_url=server.url
        ) as model:
            context = Context(someone.person_id, someone.run_id, model, sessionmaker, ANTHROPIC)
            with pytest.raises(raised) if raised else nullcontext():
                await graph.ainvoke(start_input(RESUME, "{}"), someone.config, context=context)

    assert counted_for(migrated_database_url, someone.person_id) == {
        ("interview", INTERVIEW_MODEL): of_calls(1)
    }
