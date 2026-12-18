"""The evaluation command: what it refuses, what it prints, and what LangSmith is sent."""

import json
import logging
import os
import secrets
import subprocess
import sys
import uuid
from collections.abc import Iterator, Sequence
from functools import partial
from pathlib import Path
from typing import Any, NoReturn

import pytest
from canned_anthropic import canned_anthropic, message
from canned_langsmith import CannedLangSmith, canned_langsmith
from canned_tool_use import tool_use
from per_run_database import server_url
from scripted_interviews import GOODBYE, Reply, asking, by_name, good_interview
from scripted_model import ScriptedModel, scripted
from sqlalchemy import create_engine, text

from job_board.environment_refusal import TRACING_VARIABLES
from job_board.evaluation.chooser import NONE_FITS, anthropic_chooser
from job_board.evaluation.command import (
    DATA_SET,
    DATABASE_PREFIX,
    EXIT_FINISHED,
    EXIT_REFUSED,
    EXIT_STOPPED,
    main,
)
from job_board.evaluation.people import PEOPLE
from job_board.evaluation.player import Chooser
from job_board.evaluation.settings import LANGSMITH_API, LangSmithRunSettings
from job_board.interview.model import anthropic_interviewer
from job_board.interview.tools import FINISH

ANTHROPIC_KEY = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
LANGSMITH_KEY = f"lsv2_pt_{secrets.token_hex(16)}_{secrets.token_hex(5)}"
ALONE = ["--without-langsmith"]
# Named in DATABASE_URL and never made, so a run that opened it would fail.
NO_SUCH_DATABASE = "job_board_evaluation_test_never_made"

SERVER = server_url()  # read before a test changes DATABASE_URL

SLUGS = [person.slug for person in PEOPLE]


def good_run() -> list[Reply]:
    return [reply for person in PEOPLE for reply in good_interview(person)]


@pytest.fixture
def langsmith() -> Iterator[CannedLangSmith]:
    with canned_langsmith() as server:
        yield server


@pytest.fixture(autouse=True)
def environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, langsmith: CannedLangSmith
) -> pytest.MonkeyPatch:
    """Every setting the command takes and nothing else, in a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    for name in os.environ:
        if name.startswith(("LANGSMITH_", "LANGCHAIN_")):
            monkeypatch.delenv(name)
    url = SERVER.set(database=NO_SUCH_DATABASE).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url.replace("postgresql+psycopg://", "postgresql://"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", ANTHROPIC_KEY)
    monkeypatch.setenv("LANGSMITH_API_KEY", LANGSMITH_KEY)
    monkeypatch.setenv("LANGSMITH_ENDPOINT", langsmith.url)
    return monkeypatch


def run(*arguments: str, replies: Sequence[Reply]) -> tuple[int, ScriptedModel]:
    """The command's exit code, every interview answered in turn from one script."""
    model = scripted()
    model.script.extend(replies)

    def interviewer(key: str) -> ScriptedModel:
        model.key = key
        return model

    def chooser(key: str) -> Chooser:
        assert key == ANTHROPIC_KEY
        return by_name

    code = main(list(arguments), interviewer_factory=interviewer, chooser_factory=chooser)
    assert model.key == ANTHROPIC_KEY
    return code, model


def never_built(key: str) -> NoReturn:
    raise AssertionError("no model should be built")


def refused(*arguments: str) -> bool:
    code = main(list(arguments), interviewer_factory=never_built, chooser_factory=never_built)
    return code == EXIT_REFUSED


def run_databases() -> list[str]:
    engine = create_engine(SERVER.set(database="postgres"))
    with engine.connect() as connection:
        names = connection.execute(
            text("SELECT datname FROM pg_database WHERE starts_with(datname, :prefix)"),
            {"prefix": DATABASE_PREFIX},
        )
        found = list(names.scalars())
    engine.dispose()
    return found


# Refusing to start


@pytest.mark.parametrize("value", [None, "", "  "], ids=["unset", "empty", "blank"])
@pytest.mark.parametrize(
    ("missing", "arguments"),
    [
        ("LANGSMITH_API_KEY", []),
        ("ANTHROPIC_API_KEY", []),
        ("DATABASE_URL", []),
        ("ANTHROPIC_API_KEY", ALONE),
        ("DATABASE_URL", ALONE),
    ],
)
def test_it_refuses_without_each_setting_by_name_having_sent_and_made_nothing(
    environment: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    langsmith: CannedLangSmith,
    missing: str,
    arguments: list[str],
    value: str | None,
) -> None:
    if value is None:
        environment.delenv(missing)
    else:
        environment.setenv(missing, value)
    before = run_databases()
    assert refused(*arguments)
    [line] = caplog.messages
    assert line.startswith(f"refusing to start: {missing}: ")
    assert langsmith.received == []
    assert set(run_databases()) <= set(before)


def test_it_names_every_missing_setting_at_once(
    environment: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    environment.delenv("LANGSMITH_API_KEY")
    environment.delenv("ANTHROPIC_API_KEY")
    assert refused()
    assert [line.split(": ")[1] for line in caplog.messages] == [
        "ANTHROPIC_API_KEY",
        "LANGSMITH_API_KEY",
    ]


@pytest.mark.parametrize("arguments", [[], ALONE], ids=["with", "without-langsmith"])
@pytest.mark.parametrize("variable", TRACING_VARIABLES)
def test_it_refuses_while_the_whole_process_is_traced(
    environment: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    langsmith: CannedLangSmith,
    variable: str,
    arguments: list[str],
) -> None:
    environment.setenv(variable, "true")
    assert refused(*arguments)
    assert variable in caplog.text
    assert langsmith.received == []


@pytest.mark.parametrize(
    "endpoint",
    ["http://langsmith.example.com", "https://langsmith.example.com/api", "langsmith.example.com"],
)
def test_it_refuses_a_langsmith_address_that_is_not_an_https_origin(
    environment: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, endpoint: str
) -> None:
    environment.setenv("LANGSMITH_ENDPOINT", endpoint)
    assert refused()
    assert "LANGSMITH_ENDPOINT must be" in caplog.text


def test_a_blank_langsmith_address_is_langsmiths_own(environment: pytest.MonkeyPatch) -> None:
    environment.setenv("LANGSMITH_ENDPOINT", "")
    assert LangSmithRunSettings().langsmith_endpoint == LANGSMITH_API


def test_it_refuses_when_no_database_can_be_made(
    environment: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    langsmith: CannedLangSmith,
    closed_port: int,
) -> None:
    password = secrets.token_hex(8)
    environment.setenv("DATABASE_URL", f"postgresql://me:{password}@127.0.0.1:{closed_port}/jobs")
    code, model = run(replies=good_run())
    assert (code, model.requests, langsmith.received) == (EXIT_REFUSED, [], [])
    assert "refusing to start: could not connect to PostgreSQL" in caplog.messages
    assert password not in caplog.text


def test_the_module_runs_the_command_and_refuses_without_keys(tmp_path: Path) -> None:
    kept = {name: value for name, value in os.environ.items() if name in ("PATH", "HOME")}
    finished = subprocess.run(
        [sys.executable, "-m", "job_board.evaluation"],
        cwd=tmp_path,
        env=kept,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert finished.returncode == EXIT_REFUSED
    for name in ("DATABASE_URL", "ANTHROPIC_API_KEY", "LANGSMITH_API_KEY"):
        assert f"refusing to start: {name}: " in finished.stderr


def test_help_says_what_a_run_costs(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as left:
        main(["--help"])
    assert left.value.code == 0
    assert "at most 360 times" in " ".join(capsys.readouterr().out.split())


# Without LangSmith


def test_without_langsmith_it_prints_the_marks_and_sends_langsmith_nothing(
    environment: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    langsmith: CannedLangSmith,
) -> None:
    environment.delenv("LANGSMITH_API_KEY")
    code, model = run(*ALONE, replies=good_run())
    assert code == EXIT_FINISHED
    assert model.script == []
    lines = capsys.readouterr().out.splitlines()
    assert [line.split("  ")[0] for line in lines[1:]] == [*SLUGS, "overall"]
    assert all("(100%)" in line for line in lines[1:])
    assert lines[-1].endswith("3 finished")
    assert langsmith.received == []


def test_a_poor_mark_still_exits_zero_and_a_failed_interview_does_not(
    capsys: pytest.CaptureFixture[str],
) -> None:
    stops_at_once: list[Reply] = [GOODBYE] * len(PEOPLE)
    assert run(*ALONE, replies=stops_at_once)[0] == EXIT_FINISHED
    assert "(0%)" in capsys.readouterr().out
    unknown_topic_then_nothing = [asking("?"), asking(""), *[GOODBYE] * 2]
    assert run(*ALONE, replies=unknown_topic_then_nothing)[0] == EXIT_STOPPED
    assert "failed: " in capsys.readouterr().out


def test_the_run_leaves_no_database_behind() -> None:
    before = run_databases()
    assert run(*ALONE, replies=[GOODBYE] * len(PEOPLE))[0] == EXIT_FINISHED
    assert set(run_databases()) <= set(before)


# In LangSmith


def example_names(langsmith: CannedLangSmith) -> list[str]:
    return [each["inputs"]["name"] for each in langsmith.examples.values()]


def test_it_makes_the_data_set_and_one_experiment_with_the_marks_on_each_trace(
    langsmith: CannedLangSmith, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = run(replies=good_run())
    assert code == EXIT_FINISHED
    assert "overall" in capsys.readouterr().out
    [data_set] = langsmith.data_sets.values()
    assert data_set["name"] == DATA_SET
    assert example_names(langsmith) == SLUGS
    expected = [each["outputs"]["profile"] for each in langsmith.examples.values()]
    assert expected == [person.expected.model_dump(mode="json") for person in PEOPLE]

    [experiment] = langsmith.sessions.values()
    assert experiment["reference_dataset_id"] == data_set["id"]
    tops = [each for each in langsmith.runs.values() if each.get("parent_run_id") is None]
    assert [each["reference_example_id"] for each in tops] == list(langsmith.examples)
    assert [each["outputs"]["profile"] for each in tops] == expected
    for top, person in zip(tops, PEOPLE, strict=True):
        scores: dict[str, Any] = {
            each["key"]: each.get("score", each.get("value"))
            for each in langsmith.feedback
            if each["run_id"] == top["id"]
        }
        questions = scores.pop("questions")
        assert questions >= len(person.answers)
        assert scores == {
            "fields_right": 1.0,
            "guesses": 0,
            "early_guesses": 0,
            "ended": "finished",
        }
    assert all(each["session_id"] == experiment["id"] for each in langsmith.feedback)


def test_the_interviewers_own_steps_are_traced_under_each_person(
    langsmith: CannedLangSmith,
) -> None:
    run(replies=good_run())
    models = [each for each in langsmith.runs.values() if each.get("run_type") == "llm"]
    assert len(models) == len(good_run())
    tops = {each["id"] for each in langsmith.runs.values() if not each.get("parent_run_id")}
    assert {each["trace_id"] for each in models} == tops


def test_no_key_and_no_password_is_in_anything_langsmith_is_sent(
    langsmith: CannedLangSmith, capsys: pytest.CaptureFixture[str]
) -> None:
    # With the real models, since a trace describes the model that was called.
    goodbye = tool_use(FINISH, {})
    goodbye.body["content"].insert(1, {"type": "text", "text": "Goodbye."})
    each_person = [message("Why?"), message(json.dumps({"topic": NONE_FITS})), goodbye]
    with canned_anthropic(*each_person * len(PEOPLE)) as anthropic:
        code = main(
            [],
            interviewer_factory=partial(anthropic_interviewer, base_url=anthropic.url),
            chooser_factory=partial(anthropic_chooser, base_url=anthropic.url),
        )
    assert code == EXIT_FINISHED, capsys.readouterr().out
    assert len(anthropic.received) == len(each_person) * len(PEOPLE)
    traced = [each for each in langsmith.runs.values() if each.get("run_type") == "llm"]
    assert len(traced) == len(anthropic.received)

    sent = langsmith.everything_sent()
    password = SERVER.password
    assert password is not None
    assert ANTHROPIC_KEY not in sent
    assert f":{password}@" not in sent
    assert all(each.headers["x-api-key"] == LANGSMITH_KEY for each in langsmith.received)
    assert not any(LANGSMITH_KEY in each.raw for each in langsmith.received)


def test_a_second_run_changes_only_what_the_files_changed(langsmith: CannedLangSmith) -> None:
    run(replies=good_run())
    first = {name: dict(each) for name, each in langsmith.examples.items()}
    edited, untouched, removed = langsmith.examples
    langsmith.examples[edited]["outputs"] = {"profile": "edited by hand"}
    del langsmith.examples[removed]
    stranger = str(uuid.uuid4())
    langsmith.examples[stranger] = {
        **first[edited],
        "id": stranger,
        "inputs": {"name": "a stranger"},
    }
    langsmith.received.clear()

    run(replies=good_run())
    assert sorted(example_names(langsmith)) == sorted(SLUGS)
    assert langsmith.examples[edited]["outputs"] == first[edited]["outputs"]
    assert langsmith.examples[untouched] == first[untouched]
    assert len(langsmith.data_sets) == 1
    assert len(langsmith.sent("PATCH", "/examples/bulk")[0].body) == 1
    assert len(langsmith.sent("POST", "/examples/bulk")[0].body) == 1
    assert len(langsmith.sessions) == 2


def test_a_refused_langsmith_key_stops_the_run_before_any_interview(
    langsmith: CannedLangSmith, caplog: pytest.LogCaptureFixture
) -> None:
    langsmith.refuse["GET", "/datasets"] = 401
    code, model = run(replies=good_run())
    assert (code, model.requests) == (EXIT_STOPPED, [])
    assert "LangSmith refused part of the run: LangSmithAuthError" in caplog.messages
    assert LANGSMITH_KEY not in caplog.text


def test_marks_already_paid_for_are_printed_when_langsmith_refuses_them(
    langsmith: CannedLangSmith, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    langsmith.refuse["POST", "/feedback"] = 403
    caplog.set_level(logging.ERROR)
    code, _ = run(replies=good_run())
    assert code == EXIT_STOPPED
    assert "back-end engineer" in capsys.readouterr().out
