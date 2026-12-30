"""Interviews that the version before this one left, which go on in this one."""

import json
import uuid
from typing import cast

from interview_service import (
    ANSWER,
    FIRST_QUESTION,
    GAPS,
    NEXT_QUESTION,
    RESUME,
    Service,
    answer,
    read,
    retry,
    said,
    saved,
)
from interview_service import ready as ready
from interview_service import service as service
from interview_service import someone as someone
from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.tool import invalid_tool_call
from profile_requests import Someone
from scripted_model import calling
from table_rows import run

from job_board.interview.graph import (
    INTERVIEW_MODEL_CALLS,
    Context,
    InterviewGraph,
    InterviewState,
    thread_config,
)
from job_board.interview.prompt import ANSWER_UNREAD
from job_board.providers.named import PROVIDERS


def as_the_version_before_kept_it() -> list[BaseMessage]:
    """Saved before any answer, beside a call nobody answered, and a tag shown broken."""
    saving = calling(("save_gaps", GAPS))
    saving.invalid_tool_calls = [invalid_tool_call(name="save_pay", args='{"floor', id="cut")]
    [call] = saving.tool_calls
    return [
        HumanMessage(
            [
                {"type": "text", "text": "<profile>\n{}\n</profile>"},
                {"type": "text", "text": "Please begin the interview."},
            ]
        ),
        saving,
        ToolMessage(json.dumps(GAPS), tool_call_id=call["id"], name="save_gaps"),
        AIMessage(FIRST_QUESTION),
        HumanMessage([{"type": "text", "text": "I wrote the &lt;profile> page."}]),
    ]


async def left_by_the_version_before(
    service: Service, who: Someone, messages: list[BaseMessage], *, calls: int, waiting: bool
) -> None:
    thread_id = str(uuid.uuid4())
    run(
        who.database_url,
        "INSERT INTO interviews (person_id, thread_id, failure) VALUES (:person, :thread, :why)",
        person=who.person_id(),
        thread=thread_id,
        why=None if waiting else "unexpected",
    )
    interview_graph: InterviewGraph = service.app.state.interview_graph
    kept: InterviewState = {
        "messages": cast("list[AnyMessage]", messages),
        "resume_text": RESUME,
        "profile_shown": "{}",
        "model_calls": calls,
        "calls_since_answer": 1 if waiting else 0,
        "ended": None,
    }
    config = thread_config(thread_id)
    await interview_graph.aupdate_state(config, kept, as_node="interviewer" if waiting else "ask")
    if waiting:
        sessionmaker = service.app.state.sessionmaker
        context = Context(who.person_id(), "nobody", None, sessionmaker, PROVIDERS["anthropic"])
        await interview_graph.ainvoke(None, config, context=context)


BEFORE_ENTRIES = [
    saved("gaps"),
    said("interviewer", FIRST_QUESTION),
    said("person", "I wrote the &lt;profile> page."),
]


async def test_an_interview_waiting_since_the_version_before_goes_on(
    service: Service, ready: Someone
) -> None:
    messages = [*as_the_version_before_kept_it(), AIMessage(NEXT_QUESTION)]
    await left_by_the_version_before(service, ready, messages, calls=3, waiting=True)
    found = await read(service, ready)
    assert (found["status"], found["question"]) == ("waiting", NEXT_QUESTION)
    assert found["entries"] == [*BEFORE_ENTRIES, said("interviewer", NEXT_QUESTION)]

    service.script(AIMessage("Noted. Your pay?"))
    assert (await answer(service, ready, ANSWER)).status_code == 202
    await service.settled()
    found = await read(service, ready)
    assert (found["status"], found["question"]) == ("waiting", "Noted. Your pay?")
    assert found["model_calls"] == 4
    [request] = service.model.requests
    [reply] = [one for one in request if isinstance(one, AIMessage) and one.tool_calls]
    answered = [one.tool_call_id for one in request if isinstance(one, ToolMessage)]
    assert [call["id"] for call in reply.tool_calls] == answered


async def test_a_turn_failed_in_the_version_before_is_tried_again_with_one_request(
    service: Service, ready: Someone
) -> None:
    messages = as_the_version_before_kept_it()
    await left_by_the_version_before(service, ready, messages, calls=2, waiting=False)
    found = await read(service, ready)
    assert (found["status"], found["failure"]) == ("failed", "unexpected")
    assert found["entries"] == BEFORE_ENTRIES

    service.script(AIMessage(NEXT_QUESTION))
    assert (await retry(service, ready)).status_code == 202
    await service.settled()
    found = await read(service, ready)
    assert (found["status"], found["question"]) == ("waiting", NEXT_QUESTION)
    assert len(service.model.requests) == 1


async def test_an_answer_to_the_question_asked_with_the_last_call_before_is_said_to_be_unused(
    service: Service, ready: Someone
) -> None:
    """The version before waited on that question; this one ends the interview at it."""
    messages = [*as_the_version_before_kept_it(), AIMessage(NEXT_QUESTION)]
    calls = INTERVIEW_MODEL_CALLS
    await left_by_the_version_before(service, ready, messages, calls=calls, waiting=True)
    assert (await answer(service, ready, ANSWER)).status_code == 202
    await service.settled()

    found = await read(service, ready)
    assert (found["status"], found["question"]) == ("stopped", None)
    assert found["entries"][-2:] == [said("person", ANSWER), said("notice", ANSWER_UNREAD)]
    assert service.model.requests == []
