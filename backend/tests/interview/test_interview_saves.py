"""The interviewer's tools: what a save stores, and which calls are refused."""

import json
from typing import Any, get_args

import pytest
from driven_interviews import (
    FIRST_QUESTION,
    GAPS,
    RESUME,
    Interviewee,
    Run,
    document_of,
    script,
    with_an_unread_call,
)
from driven_interviews import engine as engine
from driven_interviews import graph as graph
from driven_interviews import interview as interview
from driven_interviews import pool as pool
from driven_interviews import sessionmaker as sessionmaker
from driven_interviews import someone as someone
from driven_interviews import someone_else as someone_else
from langchain_core.messages import AIMessage, ToolMessage
from profile_requests import Someone, client_for
from scripted_model import calling
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.interview.graph import NOT_BEFORE_AN_ANSWER, NOT_WHOLE, profile_json, start_input
from job_board.interview.prompt import answer_message
from job_board.interview.tools import FINISH, SECTION_TOOLS, TOOLS, SectionName
from job_board.model_runs.tool_calls import NO_SUCH_TOOL
from job_board.profiles.profile import Profile

SAVES = [
    pytest.param(
        "save_places",
        "/profile/places",
        "places",
        {
            "remote_ok": False,
            "offices": [{"city": "Lisbon", "days_a_week": 3}, {"city": "LISBON", "days_a_week": 5}],
            "states": ["ny", "NY", "dc"],
            "will_relocate": False,
            "relocate_for": ["Example Company"],
        },
        id="places",
    ),
    pytest.param(
        "save_target_titles",
        "/profile/target-titles",
        "target_titles",
        {"titles": [" Staff Engineer ", "staff engineer", "Platform Lead"]},
        id="target-titles",
    ),
    pytest.param(
        "save_skills",
        "/profile/skills",
        "skills",
        {"skills": [{"name": "Python", "years": 0}, {"name": "python ", "years": 9}]},
        id="skills",
    ),
]


@pytest.mark.parametrize(("tool", "path", "section", "sent"), SAVES)
async def test_a_save_stores_exactly_what_the_sections_route_would(
    interview: Run,
    engine: AsyncEngine,
    migrated_database_url: str,
    tool: str,
    path: str,
    section: str,
    sent: dict[str, Any],
) -> None:
    script(interview, AIMessage(FIRST_QUESTION), calling((tool, sent)), AIMessage("Saved."))
    await interview.start()
    await interview.answer("Here it is.")

    by_route = Someone(migrated_database_url)
    try:
        async with client_for(migrated_database_url) as client:
            answered = await client.put(path, json=sent, headers=by_route.headers)
        assert answered.status_code == 200
        [(route_document, _, _)] = by_route.stored()
    finally:
        by_route.remove()
    tool_document = await document_of(engine, interview.who.person_id)
    assert tool_document == route_document
    answer = interview.model.requests[2][-1]
    assert isinstance(answer, ToolMessage)
    assert answer.status == "success"
    assert json.loads(answer.text) == route_document[section]


async def test_an_input_the_route_would_refuse_comes_back_as_an_error_and_saves_nothing(
    interview: Run, engine: AsyncEngine, someone_else: Interviewee
) -> None:
    refused = {"floor_usd": "120000", "ask_usd": 150_000, "person_id": someone_else.person_id}
    script(
        interview,
        AIMessage(FIRST_QUESTION),
        calling(("save_pay", refused)),
        AIMessage("Let me fix that."),
    )
    await interview.start()
    await interview.answer("At least 120,000.")

    answer = interview.model.requests[2][-1]
    assert isinstance(answer, ToolMessage)
    assert answer.status == "error"
    assert (
        answer.text == "Refused, and nothing saved: floor_usd: int_type; person_id: extra_forbidden"
    )
    assert await document_of(engine, interview.who.person_id) is None
    assert await document_of(engine, someone_else.person_id) is None


async def test_a_save_writes_the_contexts_person_alone(
    interview: Run, engine: AsyncEngine, someone_else: Interviewee
) -> None:
    script(
        interview,
        AIMessage(FIRST_QUESTION),
        calling(("save_gaps", GAPS)),
        AIMessage("Without Kubernetes, then."),
    )
    await interview.start()
    await interview.answer("Without Kubernetes.")

    assert await document_of(engine, interview.who.person_id) == {"gaps": GAPS}
    assert await document_of(engine, someone_else.person_id) is None


async def test_a_save_before_the_person_has_answered_is_refused_and_saves_nothing(
    interview: Run, engine: AsyncEngine
) -> None:
    """All the model has read by then is a resume, a profile and other people's job titles."""
    script(
        interview,
        calling(("save_gaps", GAPS), text="Saved your gaps."),
        AIMessage(FIRST_QUESTION),
        calling(("save_gaps", GAPS)),
        AIMessage("Saved your gaps."),
    )
    await interview.start()

    heard = interview.model.requests[1][-1]
    assert isinstance(heard, ToolMessage)
    assert (heard.status, heard.text) == ("error", NOT_BEFORE_AN_ANSWER)
    assert await document_of(engine, interview.who.person_id) is None
    assert await interview.question() == FIRST_QUESTION

    await interview.answer("Without Kubernetes.")
    assert await document_of(engine, interview.who.person_id) == {"gaps": GAPS}


async def test_a_call_whose_input_was_not_whole_is_answered_and_saves_nothing(
    interview: Run, engine: AsyncEngine
) -> None:
    both = with_an_unread_call(
        calling(("save_gaps", GAPS), text="Saving your gaps and your pay."), "save_pay"
    )
    script(interview, AIMessage(FIRST_QUESTION), both, AIMessage("Your pay, once more?"))
    await interview.start()
    await interview.answer("Without Kubernetes, and at least 120,000.")

    *_, saved, unread = interview.model.requests[2]
    assert isinstance(saved, ToolMessage) and isinstance(unread, ToolMessage)
    assert (saved.name, saved.status) == ("save_gaps", "success")
    assert (unread.name, unread.tool_call_id) == ("save_pay", "toolu_unread")
    assert (unread.status, unread.text) == ("error", NOT_WHOLE)
    # No save ran for it, not even one with an empty input.
    assert await document_of(engine, interview.who.person_id) == {"gaps": GAPS}


async def test_an_unknown_tool_comes_back_as_an_error(interview: Run, engine: AsyncEngine) -> None:
    script(interview, calling(("save_salary", {"usd": 1})), AIMessage("Sorry."))
    await interview.start()

    answer = interview.model.requests[1][-1]
    assert isinstance(answer, ToolMessage)
    assert answer.status == "error"
    assert "save_salary" not in answer.text
    assert await document_of(engine, interview.who.person_id) is None


async def test_a_save_of_a_section_no_longer_there_waiting_to_run_is_refused_and_the_model_goes_on(
    interview: Run, engine: AsyncEngine
) -> None:
    """The process ended between the reply and its tools, and the next one has no such section."""
    shown = await profile_json(interview.sessionmaker, interview.who.person_id)
    opened = start_input(RESUME, shown)
    pace = calling(("save_pace", {"leads_per_day": 10, "brief_from_score": None}))
    said = [*opened["messages"], AIMessage("How many a day?"), answer_message("Ten.", None), pace]
    await interview.graph.aupdate_state(
        interview.who.config, {**opened, "messages": said}, as_node="interviewer"
    )
    assert (await interview.snapshot()).next == ("tools",)

    script(interview, AIMessage(FIRST_QUESTION), AIMessage("And your pay?"))
    await interview.graph.ainvoke(None, interview.who.config, context=interview.context)

    heard = interview.model.requests[0][-1]
    assert isinstance(heard, ToolMessage)
    assert (heard.status, heard.text) == ("error", NO_SUCH_TOOL)
    assert await interview.question() == FIRST_QUESTION
    await interview.answer("Staff engineer.")
    assert await interview.question() == "And your pay?"
    assert await document_of(engine, interview.who.person_id) is None


def property_names(schema: Any) -> set[str]:
    """Every property name anywhere in a JSON schema."""
    if isinstance(schema, list):
        return {name for item in schema for name in property_names(item)}
    if not isinstance(schema, dict):
        return set()
    names = set(schema.get("properties", {}))
    return names | {name for value in schema.values() for name in property_names(value)}


def test_the_tools_are_one_save_per_section_and_the_finish_and_none_takes_a_person() -> None:
    assert [tool["name"] for tool in TOOLS] == [
        "save_target_titles",
        "save_title_range",
        "save_places",
        "save_pay",
        "save_skills",
        "save_gaps",
        "save_deal_breakers",
        "save_companies",
        "save_own_rules",
        FINISH,
    ]
    assert [tool.section for tool in SECTION_TOOLS] == list(get_args(SectionName))
    assert set(get_args(SectionName)) == set(Profile.model_fields)
    names = property_names([tool["input_schema"] for tool in TOOLS])
    assert "titles" in names and "days_a_week" in names  # the walk reaches nested fields
    assert [name for name in names if "person" in name or name.endswith("_id")] == []
    assert "$ref" not in json.dumps(TOOLS) and "$defs" not in json.dumps(TOOLS)
