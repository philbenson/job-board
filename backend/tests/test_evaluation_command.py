"""The evaluation command: what it refuses, what it prints, and what LangSmith is sent."""

import gc
import json
import os
import secrets
import signal
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractAsyncContextManager, contextmanager
from functools import partial
from pathlib import Path
from typing import Any, NoReturn

import langgraph.types
import pytest
from canned_anthropic import canned_anthropic, error, message
from canned_langsmith import CannedLangSmith, canned_langsmith
from canned_tool_use import tool_use
from langsmith import Client
from langsmith.env import get_langchain_env_var_metadata
from langsmith.utils import get_env_var
from per_run_database import existing, server_url
from repository_paths import BACKEND
from scripted_interviews import SHORTEST, Reply, asking, by_name, good_interview
from scripted_model import Openings, ScriptedModel, scripted
from sqlalchemy import URL, make_url
from with_anthropic import anthropic_chooser, anthropic_interviewer

from job_board.environment_refusal import TRACING_VARIABLES
from job_board.evaluation.chooser import NONE_FITS
from job_board.evaluation.command import (
    DATA_SET,
    EXIT_FINISHED,
    EXIT_REFUSED,
    EXIT_STOPPED,
    main,
)
from job_board.evaluation.data_set import update_data_set
from job_board.evaluation.people import PEOPLE
from job_board.evaluation.person import Answer
from job_board.evaluation.player import Chooser
from job_board.evaluation.run_database import run_database
from job_board.evaluation.settings import LANGSMITH_API, MEASURED, LangSmithRunSettings
from job_board.interview.model import EFFORT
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


def run(
    *arguments: str, replies: Sequence[Reply], choose: Chooser = by_name
) -> tuple[int, ScriptedModel]:
    """The command's exit code, every interview answered in turn from one script."""
    model = scripted()
    model.script.extend(replies)
    openings = Openings()

    def interviewer(key: str) -> AbstractAsyncContextManager[ScriptedModel]:
        model.key = key
        return openings.of(model)

    def chooser(key: str) -> AbstractAsyncContextManager[Chooser]:
        assert key == ANTHROPIC_KEY
        return openings.of(choose)

    code = main(list(arguments), interviewer_factory=interviewer, chooser_factory=chooser)
    assert model.key == ANTHROPIC_KEY
    assert openings.still_open == 0
    return code, model


def never_built(key: str) -> NoReturn:
    raise AssertionError("no model should be built")


def refused(*arguments: str) -> bool:
    code = main(list(arguments), interviewer_factory=never_built, chooser_factory=never_built)
    return code == EXIT_REFUSED


def named_rows(capsys: pytest.CaptureFixture[str]) -> list[str]:
    """Who has a row in the printed table, after what LangSmith's library prints of its own."""
    _, _, table = capsys.readouterr().out.partition("fields right")
    return [line.split("  ")[0] for line in table.splitlines()[1:] if "(" in line]


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the databases the command makes in this test.

    The server is shared with the other copies of this repository, so its list of
    databases can grow by one that another copy's run has just made.
    """
    names: list[str] = []

    @contextmanager
    def noted(server: URL, prefix: str) -> Iterator[str]:
        with run_database(server, prefix) as url:
            names.append(str(make_url(url).database))
            yield url

    monkeypatch.setattr("job_board.evaluation.command.run_database", noted)
    return names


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
    made: list[str],
    missing: str,
    arguments: list[str],
    value: str | None,
) -> None:
    if value is None:
        environment.delenv(missing)
    else:
        environment.setenv(missing, value)
    assert refused(*arguments)
    [line] = caplog.messages
    assert line.startswith(f"refusing to start: {missing}: ")
    assert langsmith.received == []
    assert made == []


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


# Each sends a trace, or part of one, elsewhere than the settings say.
ELSEWHERE = [
    "RUNS_ENDPOINTS",
    "WORKSPACE_ID",
    "FAILED_TRACES_DIR",
    "TEST_CACHE",
]


@pytest.mark.parametrize("prefix", ["LANGSMITH_", "LANGCHAIN_"])
@pytest.mark.parametrize("name", ELSEWHERE)
def test_it_refuses_a_setting_that_would_send_traces_elsewhere_and_never_repeats_its_value(
    environment: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    langsmith: CannedLangSmith,
    prefix: str,
    name: str,
) -> None:
    environment.setenv(prefix + name, "a-value-of-its-own")
    assert refused()
    assert f"refusing to start: {prefix}{name} " in caplog.text
    assert "a-value-of-its-own" not in caplog.text
    assert langsmith.received == []


def test_a_setting_that_says_where_traces_go_stops_no_run_that_sends_none(
    environment: pytest.MonkeyPatch, langsmith: CannedLangSmith
) -> None:
    environment.setenv("LANGSMITH_RUNS_ENDPOINTS", json.dumps({langsmith.url: "a-key"}))
    code, _ = run(*ALONE, replies=good_run())
    assert code == EXIT_FINISHED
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
    # A client's own thread asks LangSmith for its limits as soon as there is a client,
    # which may be before the refusal or after it.
    environment.setattr("langsmith.client._tracing_control_thread_func", lambda _client: None)
    password = secrets.token_hex(8)
    environment.setenv("DATABASE_URL", f"postgresql://me:{password}@127.0.0.1:{closed_port}/jobs")
    code, model = run(replies=good_run())
    assert (code, model.requests, langsmith.received) == (EXIT_REFUSED, [], [])
    assert "refusing to start: could not connect to PostgreSQL" in caplog.messages
    assert password not in caplog.text


def test_the_module_runs_the_command_and_refuses_without_keys(tmp_path: Path) -> None:
    kept = {
        name: value for name, value in os.environ.items() if name in ("PATH", "HOME", "PYTHONPATH")
    }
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
    measured, *lines = capsys.readouterr().out.splitlines()
    assert measured.startswith(f"Measured: {MEASURED.model}, effort {EFFORT}, instructions ")
    assert [line.split("  ")[0] for line in lines[1:]] == [*SLUGS, "overall"]
    assert all("(100%)" in line for line in lines[1:])
    assert lines[-1].endswith("3 finished")
    assert langsmith.received == []


def test_the_line_above_the_table_changes_when_the_interviewers_instructions_do(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(*ALONE, replies=SHORTEST * len(PEOPLE))
    before = capsys.readouterr().out.splitlines()[0]
    monkeypatch.setattr("job_board.evaluation.command.INSTRUCTIONS", "Ask it another way.")
    run(*ALONE, replies=SHORTEST * len(PEOPLE))
    assert capsys.readouterr().out.splitlines()[0] != before


def test_a_poor_mark_still_exits_zero_and_a_failed_interview_does_not(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(*ALONE, replies=SHORTEST * len(PEOPLE))[0] == EXIT_FINISHED
    assert "(0%)" in capsys.readouterr().out
    unknown_topic_then_nothing = [asking("?"), asking(""), *SHORTEST * 2]
    assert run(*ALONE, replies=unknown_topic_then_nothing)[0] == EXIT_STOPPED
    assert "failed: " in capsys.readouterr().out


def test_the_run_leaves_no_database_behind(made: list[str]) -> None:
    assert run(*ALONE, replies=SHORTEST * len(PEOPLE))[0] == EXIT_FINISHED
    assert len(made) == 1
    assert existing(SERVER, made) == set()


def test_an_interview_that_breaks_is_named_by_its_kind_and_the_next_person_still_runs(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    first, _, third = PEOPLE
    replies = [*good_interview(first), RuntimeError("said in confidence"), *good_interview(third)]
    code, model = run(*ALONE, replies=replies)
    assert code == EXIT_STOPPED
    assert model.script == []
    printed = capsys.readouterr().out
    assert [line.split("  ")[0] for line in printed.splitlines()[2:]] == [
        first.slug,
        third.slug,
        "overall",
        f"no marks for {SLUGS[1]}: the overall line leaves them out",
    ]
    assert caplog.messages[-2:] == [
        f"the interview of {SLUGS[1]} failed: RuntimeError",
        f"no marks for {SLUGS[1]}",
    ]
    assert "said in confidence" not in caplog.text


@pytest.mark.parametrize("arguments", [[], ALONE], ids=["with", "without-langsmith"])
def test_a_refused_anthropic_key_leaves_nobody_else_to_be_interviewed(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, arguments: list[str]
) -> None:
    with canned_anthropic(error(401, "authentication_error")) as anthropic:
        code = main(
            arguments,
            interviewer_factory=partial(anthropic_interviewer, base_url=anthropic.url),
            chooser_factory=partial(anthropic_chooser, base_url=anthropic.url),
        )
        assert (code, len(anthropic.received)) == (EXIT_STOPPED, 1)
    printed = capsys.readouterr().out
    assert "failed: rejected" in printed
    assert f"no marks for {', '.join(SLUGS[1:])}: " in printed
    said = "the key itself failed (rejected), so nobody else is interviewed"
    assert caplog.messages.count(said) == 1


@pytest.mark.parametrize("arguments", [[], ALONE], ids=["with", "without-langsmith"])
def test_the_marks_got_so_far_are_printed_when_the_owner_stops_the_run(
    capsys: pytest.CaptureFixture[str], made: list[str], arguments: list[str]
) -> None:
    async def then_stop(question: str, answers: Sequence[Answer]) -> str | None:
        if question == "titles":
            signal.raise_signal(signal.SIGINT)  # what Ctrl-C sends
        return await by_name(question, answers)

    replies = [*SHORTEST, asking("titles"), *SHORTEST]
    with pytest.raises(KeyboardInterrupt):
        run(*arguments, replies=replies, choose=then_stop)
    assert named_rows(capsys) == [SLUGS[0], "overall"]
    gc.collect()  # a connection left open is an error here, not in whichever test comes next
    assert len(made) == 1
    assert existing(SERVER, made) == set()


# In LangSmith


def example_names(langsmith: CannedLangSmith) -> list[str]:
    return [each["inputs"]["name"] for each in langsmith.examples.values()]


as_batches_and_as_multipart = pytest.mark.parametrize(
    "multipart", [False, True], ids=["batches", "multipart"]
)


@as_batches_and_as_multipart
def test_it_makes_the_data_set_and_one_experiment_with_the_marks_on_each_trace(
    langsmith: CannedLangSmith, capsys: pytest.CaptureFixture[str], multipart: bool
) -> None:
    langsmith.multipart = multipart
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
            each["key"]: each["value"] if each.get("score") is None else each["score"]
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


@pytest.fixture
def environment_read_afresh() -> Iterator[None]:
    """LangSmith's library keeps what it read of the environment for the life of the process."""
    forget: Callable[[], None] = get_env_var.cache_clear  # type: ignore[attr-defined]
    forget()
    get_langchain_env_var_metadata.cache_clear()
    yield
    forget()
    get_langchain_env_var_metadata.cache_clear()


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("LANGSMITH_TRACING_SAMPLING_RATE", "0"),
        ("LANGSMITH_HIDE_INPUTS", "true"),
        ("LANGSMITH_HIDE_OUTPUTS", "true"),
        ("LANGSMITH_HIDE_METADATA", "true"),
        ("LANGSMITH_TRACING_MODE", "otel"),
        ("LANGSMITH_OTEL_ENABLED", "true"),
        ("LANGSMITH_OTEL_ONLY", "true"),
    ],
)
@pytest.mark.usefixtures("environment_read_afresh")
def test_settings_meant_for_another_project_leave_nothing_out_of_the_experiment(
    environment: pytest.MonkeyPatch, langsmith: CannedLangSmith, variable: str, value: str
) -> None:
    environment.setenv(variable, value)
    code, _ = run(replies=good_run())
    assert code == EXIT_FINISHED
    assert len(langsmith.feedback) == 5 * len(PEOPLE)
    models = [each for each in langsmith.runs.values() if each.get("run_type") == "llm"]
    assert len(models) == len(good_run())
    assert all(each["inputs"] and each["outputs"] for each in models)
    assert all(each["extra"]["metadata"] for each in models)


@pytest.mark.usefixtures("environment_read_afresh")
def test_no_variable_of_another_project_is_written_into_a_trace(
    environment: pytest.MonkeyPatch, langsmith: CannedLangSmith
) -> None:
    environment.setenv("LANGCHAIN_CUSTOM_HEADERS", "Authorization: Bearer a-token-of-its-own")
    code, _ = run(replies=good_run())
    assert code == EXIT_FINISHED
    assert langsmith.runs
    assert "a-token-of-its-own" not in langsmith.everything_sent()


def test_a_langsmith_profile_on_this_computer_chooses_no_workspace(
    environment: pytest.MonkeyPatch, langsmith: CannedLangSmith, tmp_path: Path
) -> None:
    profiles = {"other": {"workspace_id": str(uuid.uuid4())}}
    file = tmp_path / "config.json"
    file.write_text(json.dumps({"current_profile": "other", "profiles": profiles}))
    environment.setenv("LANGSMITH_CONFIG_FILE", str(file))
    code, _ = run(replies=good_run())
    assert code == EXIT_FINISHED
    assert langsmith.received
    assert not any("x-tenant-id" in each.headers for each in langsmith.received)


def test_a_traceback_keeps_its_files_names_and_none_of_this_computers_folders(
    langsmith: CannedLangSmith,
) -> None:
    run(replies=good_run())
    # LangGraph raises an error to wait for each answer, so every interview has some.
    errors = [each["error"] for each in langsmith.runs.values() if each.get("error")]
    assert errors
    assert all('File "graph.py", line ' in each for each in errors)
    sent = langsmith.everything_sent()
    for folder in (Path.home(), BACKEND, Path(langgraph.types.__file__).parent):
        assert str(folder) not in sent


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


@as_batches_and_as_multipart
@pytest.mark.parametrize("refused", ["traces", "marks"])
def test_the_marks_are_printed_and_the_run_fails_when_langsmith_refuses_any_of_it(
    langsmith: CannedLangSmith,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    multipart: bool,
    refused: str,
) -> None:
    langsmith.multipart = multipart
    traces = "/runs/multipart" if multipart else "/runs/batch"
    langsmith.refuse["POST", traces if refused == "traces" else "/feedback"] = 403
    code, _ = run(replies=good_run())
    assert code == EXIT_STOPPED
    assert SLUGS[0] in capsys.readouterr().out
    assert (langsmith.runs if refused == "traces" else langsmith.feedback) in ({}, [])
    [line] = [each for each in caplog.messages if each.startswith("LangSmith refused")]
    assert line == "LangSmith refused part of the run: LangSmithError"


def twice_over(monkeypatch: pytest.MonkeyPatch, langsmith: CannedLangSmith) -> None:
    """Holds each person twice once the data set is brought up to date, as two first runs can."""

    def update(client: Client, *described: Any) -> None:
        update_data_set(client, *described)
        for held in list(langsmith.examples.values()):
            again = str(uuid.uuid4())
            langsmith.examples[again] = {**held, "id": again}

    monkeypatch.setattr("job_board.evaluation.command.update_data_set", update)


def test_a_person_the_data_set_holds_twice_is_interviewed_once_and_marked_on_both_traces(
    monkeypatch: pytest.MonkeyPatch, langsmith: CannedLangSmith, capsys: pytest.CaptureFixture[str]
) -> None:
    twice_over(monkeypatch, langsmith)
    code, model = run(replies=good_run() * 2)
    assert len(langsmith.examples) == 2 * len(PEOPLE)
    assert len(model.requests) == len(good_run())
    assert code == EXIT_FINISHED
    assert named_rows(capsys) == [*SLUGS, "overall"]
    tops = {each["id"] for each in langsmith.runs.values() if not each.get("parent_run_id")}
    assert len(tops) == 2 * len(PEOPLE)
    assert {each["run_id"] for each in langsmith.feedback} == tops


def test_a_person_held_twice_whose_interview_broke_is_not_paid_for_again(
    monkeypatch: pytest.MonkeyPatch, langsmith: CannedLangSmith
) -> None:
    twice_over(monkeypatch, langsmith)
    code, model = run(replies=[RuntimeError(), *SHORTEST * 3])
    assert code == EXIT_STOPPED
    assert model.script == SHORTEST
