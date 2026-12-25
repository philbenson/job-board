"""Measuring the ratings: what the command refuses, sends, prints and never sends anywhere."""

import asyncio
import json
import os
import secrets
import signal
from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager, nullcontext
from functools import partial
from pathlib import Path
from typing import Any, NoReturn

import pytest
from canned_anthropic import canned_anthropic, error, message, rating
from canned_langsmith import CannedLangSmith, canned_langsmith
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableLambda
from langsmith import Client, tracing_context
from scripted_interviews import by_name, good_interview
from scripted_model import Openings, scripted
from with_anthropic import anthropic_model, prompt_messages

from job_board.environment_refusal import TRACING_VARIABLES
from job_board.evaluation.command import EXIT_FINISHED, EXIT_REFUSED, EXIT_STOPPED, main
from job_board.evaluation.people import PEOPLE
from job_board.evaluation.ratings.labeled_set import INVENTED, read_labeled_set
from job_board.providers import anthropic_chat
from job_board.scoring import graph
from job_board.scoring.batch import text_to_rate
from job_board.scoring.model import Rating, RatingModel
from job_board.scoring.profile_text import profile_text

KEY = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
# The two postings of the invented set the service's own search leaves out.
OUTSIDE = {23, 24}


@pytest.fixture
def langsmith() -> Iterator[CannedLangSmith]:
    with canned_langsmith() as server:
        yield server


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """The one setting the command takes and nothing else, in a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    for name in os.environ:
        if name.startswith(("LANGSMITH_", "LANGCHAIN_")):
            monkeypatch.delenv(name)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    return monkeypatch


def never_built(key: str) -> NoReturn:
    raise AssertionError("no model should be built")


def refused(*arguments: str) -> bool:
    return main(["ratings", *arguments], rating_model_factory=never_built) == EXIT_REFUSED


def run(*arguments: str, answer: Callable[[int], object]) -> tuple[int, list[list[BaseMessage]]]:
    """The exit code and every request, the first answered by ``answer(1)`` and so on."""
    requests: list[list[BaseMessage]] = []
    openings = Openings()

    async def reply(messages: LanguageModelInput) -> object:
        assert isinstance(messages, list)
        requests.append([each for each in messages if isinstance(each, BaseMessage)])
        answered = answer(len(requests))
        await asyncio.sleep(0)  # where an interrupt sent by the answer lands
        return answered

    def factory(key: str) -> AbstractAsyncContextManager[RatingModel]:
        assert key == KEY
        return openings.of(RunnableLambda(reply))

    code = main(["ratings", *arguments], rating_model_factory=factory)
    assert openings.still_open == 0
    return code, requests


def three(_: int) -> Rating:
    return Rating(score=3, reason="Neither near nor far.", fit=50)


def labels_file(folder: Path, *labels: int) -> str:
    postings = [
        {
            "title": "Backend Engineer",
            "company_name": "Fennimore Ledgers",
            "location": None,
            "content_html": "<p>Python services.</p>",
            "label": label,
        }
        for label in labels
    ]
    path = folder / "labels.json"
    profile = {"target_titles": ["Backend Engineer"]}
    path.write_text(json.dumps({"profile": profile, "postings": postings}))
    return str(path)


# Refusing to start


@pytest.mark.parametrize("value", [None, "", " "], ids=["unset", "empty", "blank"])
def test_it_refuses_without_an_anthropic_key(
    environment: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, value: str | None
) -> None:
    if value is None:
        environment.delenv("ANTHROPIC_API_KEY")
    else:
        environment.setenv("ANTHROPIC_API_KEY", value)
    assert refused()
    [line] = caplog.messages
    assert line.startswith("refusing to start: ANTHROPIC_API_KEY: ")


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        *((name, "true") for name in TRACING_VARIABLES),
        ("ANTHROPIC_CUSTOM_HEADERS", "x-extra: 1"),
        ("ANTHROPIC_LOG", "debug"),
    ],
)
def test_it_refuses_the_settings_the_scoring_command_refuses(
    environment: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, variable: str, value: str
) -> None:
    environment.setenv(variable, value)
    assert refused()
    assert variable in caplog.text


def test_it_refuses_a_file_with_faults_and_names_them_all(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert refused(labels_file(tmp_path, 0, 3, 9))
    assert caplog.messages == [
        "refusing to start: posting 1: label: Input should be greater than or equal to 1",
        "refusing to start: posting 3: label: Input should be less than or equal to 5",
    ]


def test_it_refuses_a_file_inside_the_repository(caplog: pytest.LogCaptureFixture) -> None:
    assert refused(str(INVENTED.parent / "mine.json"))
    assert "keep it outside the repository" in caplog.text


@pytest.mark.parametrize("arguments", [["--times", "2"], ["--calls", "24"]])
def test_it_refuses_more_calls_than_the_limit_and_names_the_flag(
    caplog: pytest.LogCaptureFixture, arguments: list[str]
) -> None:
    assert refused(*arguments)
    calls = 25 * (2 if "--times" in arguments else 1)
    [line] = caplog.messages
    assert f"would call the model {calls} times" in line
    assert f"--calls {calls}" in line


@pytest.mark.parametrize("arguments", [["--times", "0"], ["--calls", "0"], ["--times", "x"]])
def test_a_count_must_be_a_whole_number_from_one(
    capsys: pytest.CaptureFixture[str], arguments: list[str]
) -> None:
    with pytest.raises(SystemExit) as left:
        refused(*arguments)
    assert left.value.code == EXIT_REFUSED
    said = f"argument {arguments[0]}: must be a whole number from 1"
    assert capsys.readouterr().err.splitlines()[-1].endswith(said)


def test_help_says_where_a_real_file_belongs_and_what_a_run_costs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["ratings", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "outside this repository, which is public" in said
    assert "one call to the model for each posting" in said


# The run


def test_the_invented_set_is_sent_as_the_service_would_send_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, requests = run(answer=three)
    labeled = read_labeled_set(INVENTED)
    profile = profile_text(labeled.profile)
    assert requests == [
        prompt_messages(profile, text_to_rate(posting.as_chosen(number)))
        for number, posting in enumerate(labeled.postings, 1)
        if number not in OUTSIDE
    ]
    assert code == EXIT_FINISHED
    printed = " ".join(capsys.readouterr().out.split())
    assert (labeled.about or "no words about it") in printed
    assert "27 postings in the file, 25 to rate: 25 calls planned, 25 rated" in printed
    assert "equal to the label: 6 of 25 (24%); always answering 1 gives 7" in printed
    assert "within one of it: 16 of 25 (64%); always answering 2 gives 18" in printed
    assert "Left out before any rating, as the service leaves them out: 2, of which 0" in printed


def test_a_flag_allows_more_calls_and_each_posting_is_rated_that_many_times(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = labels_file(tmp_path, *[3] * 11)
    code, requests = run(path, "--times", "3", "--calls", "33", answer=three)
    assert (code, len(requests)) == (EXIT_FINISHED, 33)
    assert "given one score every time: 11 of 11" in " ".join(capsys.readouterr().out.split())


def canned_run(*replies: Any, arguments: list[str]) -> tuple[int, int]:
    """The exit code and the requests made, through the real client and a local server."""
    with canned_anthropic(*replies) as server:
        code = main(arguments, rating_model_factory=partial(anthropic_model, base_url=server.url))
        assert all(each.headers["authorization"] == f"Bearer {KEY}" for each in server.received)
        return code, len(server.received)


def test_a_failed_request_leaves_the_next_posting_to_be_rated_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    replies = (
        error(500, "api_error", "quoting the request"),
        message("no rating at all"),
        message('{"score": 3, "rea', stop_reason="max_tokens"),
        rating(3, "In the middle.", fit=50),
    )
    code, asked = canned_run(*replies, arguments=["ratings", labels_file(tmp_path, 3, 3, 3, 3)])
    assert (code, asked) == (EXIT_STOPPED, 4)
    printed = " ".join(capsys.readouterr().out.split())
    assert "4 calls planned, 1 rated" in printed
    assert "request failed: 1 (1 server-error)" in printed
    assert "no rating in the answer (refusals are here): 1" in printed
    assert "answer cut off at the token limit: 1" in printed
    # Three answers of ten and ten: a failed request names no tokens, an unreadable one does.
    assert "Tokens: 30 read (0 of them from the cache), 30 written" in printed
    assert "posting 1: the request failed: server-error" in caplog.messages
    assert "quoting" not in caplog.text


def test_a_rating_longer_than_the_service_allows_one_is_a_failed_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(graph, "reply_seconds", lambda provider: 0.2)
    asked: list[LanguageModelInput] = []

    async def slow_at_first(messages: LanguageModelInput) -> Rating:
        asked.append(messages)
        if len(asked) == 1:
            await asyncio.sleep(1)
        return three(len(asked))

    path = labels_file(tmp_path, 3, 3)
    model = nullcontext(RunnableLambda(slow_at_first))
    code = main(["ratings", path], rating_model_factory=lambda key: model)
    assert (code, len(asked)) == (EXIT_STOPPED, 2)
    printed = " ".join(capsys.readouterr().out.split())
    assert "2 calls planned, 1 rated" in printed
    assert "request failed: 1 (1 timed-out)" in printed


def test_a_connection_that_never_completes_is_told_from_a_slow_reply(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    silent_port: int,
) -> None:
    monkeypatch.setattr(anthropic_chat, "CONNECT_SECONDS", 0.5)
    url = f"https://127.0.0.1:{silent_port}"  # accepted, its encryption never agreed
    factory = partial(anthropic_model, base_url=url, timeout_seconds=1.0)
    assert main(["ratings", labels_file(tmp_path, 3)], rating_model_factory=factory) == EXIT_STOPPED
    assert "request failed: 1 (1 connection-error)" in " ".join(capsys.readouterr().out.split())


def test_answers_without_a_rating_are_no_failure_of_the_run(tmp_path: Path) -> None:
    code, _ = canned_run(message("no"), arguments=["ratings", labels_file(tmp_path, 3)])
    assert code == EXIT_FINISHED


def test_it_stops_after_three_failures_in_a_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    replies = (error(500, "api_error"), rating(3, "Good."), error(529, "overloaded_error"))
    path = labels_file(tmp_path, *[3] * 8)
    assert canned_run(*replies, arguments=["ratings", path]) == (EXIT_STOPPED, 5)
    assert "never answered: 3" in " ".join(capsys.readouterr().out.split())


def test_it_stops_at_once_when_the_key_is_refused(tmp_path: Path) -> None:
    replies = (error(401, "authentication_error"),)
    path = labels_file(tmp_path, 3, 3)
    assert canned_run(*replies, arguments=["ratings", path]) == (EXIT_STOPPED, 1)


def test_an_unexpected_failure_ends_the_run_and_is_named_by_its_kind_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    def broken(number: int) -> Rating:
        if number == 2:
            raise ValueError(f"quoting {KEY}")
        return three(number)

    code, requests = run(labels_file(tmp_path, 3, 3, 3), answer=broken)
    assert (code, len(requests)) == (EXIT_STOPPED, 2)
    printed = " ".join(capsys.readouterr().out.split())
    assert "3 calls planned, 1 rated" in printed
    assert "request failed: 1 (1 unexpected: ValueError)" in printed
    assert "never answered: 1" in printed
    assert "posting 2: the request failed: unexpected: ValueError" in caplog.messages
    assert KEY not in caplog.text + printed


def test_what_was_paid_for_is_printed_when_the_run_is_interrupted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def then_stop(number: int) -> Rating:
        if number == 2:
            signal.raise_signal(signal.SIGINT)  # what Ctrl-C sends
        return three(number)

    with pytest.raises(KeyboardInterrupt):
        run(labels_file(tmp_path, 3, 3), answer=then_stop)
    printed = " ".join(capsys.readouterr().out.split())
    assert "2 calls planned, 1 rated" in printed
    assert "never answered: 1" in printed


# Nothing of a person's reaches LangSmith


def test_it_sends_langsmith_nothing_though_everything_around_it_is_traced(
    tmp_path: Path, environment: pytest.MonkeyPatch, langsmith: CannedLangSmith
) -> None:
    environment.setenv("LANGSMITH_API_KEY", "lsv2_pt_invented")
    environment.setenv("LANGSMITH_ENDPOINT", langsmith.url)
    client = Client(api_url=langsmith.url, api_key="lsv2_pt_invented")
    with tracing_context(enabled=True, client=client):
        code, _ = canned_run(
            rating(3, "Good.", fit=50), arguments=["ratings", labels_file(tmp_path, 3)]
        )
    client.flush()
    client.close()
    assert code == EXIT_FINISHED
    # The client asks the server what it can do; a trace would be posted.
    assert {each.method for each in langsmith.received} <= {"GET"}


def test_interviews_kept_in_langsmith_leave_the_ratings_after_them_untraced(
    tmp_path: Path,
    environment: pytest.MonkeyPatch,
    langsmith: CannedLangSmith,
    module_database_url: str,
) -> None:
    environment.setenv("DATABASE_URL", module_database_url)
    environment.setenv("LANGSMITH_API_KEY", "lsv2_pt_invented")
    environment.setenv("LANGSMITH_ENDPOINT", langsmith.url)
    model = scripted()
    model.script.extend(reply for person in PEOPLE for reply in good_interview(person))
    ended = main(
        [],
        interviewer_factory=lambda key: nullcontext(model),
        chooser_factory=lambda key: nullcontext(by_name),
    )
    assert ended == EXIT_FINISHED
    sent = len(langsmith.received)
    assert sent > 0  # the interviews were traced, so the server would have seen a rating's
    code, _ = canned_run(
        rating(3, "Good.", fit=50), arguments=["ratings", labels_file(tmp_path, 3)]
    )
    assert (code, len(langsmith.received)) == (EXIT_FINISHED, sent)
