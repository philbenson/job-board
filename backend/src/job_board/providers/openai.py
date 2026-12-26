"""OpenAI: all that is its own but the class of its chat model, in ``openai_chat``.

Invariant: the key goes only to OpenAI's API, as the request's only credential.
The address is set here over anything the environment says, and no redirect from
it is followed. The client reads an organization and a project from the
environment, and would name them beside the key, so both are taken off. A chat
model is given the key as ``api_key``, which LangChain keeps as a secret, and in
a client built here, which prints as no more than its class.

Every request is one to the Responses API that asks OpenAI to store nothing.

Its client and LangChain's for it are imported by the functions that need them,
as ``provider`` asks.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast

import httpx2
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.runnables import Runnable
from langchain_core.utils.function_calling import convert_to_openai_function

from job_board.model_key.failure import KeyFailure
from job_board.providers.failed_requests import (
    UnreadableReply,
    blocked,
    never_connected,
    refused,
)
from job_board.providers.history import prepared, written_by
from job_board.providers.provider import (
    CONNECT_SECONDS,
    AnswerForm,
    ChatLimits,
    Ending,
    KeyRefusal,
    OfTheKey,
    Page,
    Price,
    Provider,
    RefusedSetting,
    ReplyFailed,
    TokenCounts,
    Tool,
    only_broken_calls,
)
from job_board.providers.set_form import reading

if TYPE_CHECKING:
    import openai

# Chosen on 2026-12-24, when OpenAI called it "our go-to model for everyday work":
# https://developers.openai.com/api/docs/models/gpt-6.2-sol
MODEL = "gpt-6.2-sol"
# Named here so that no environment variable can send people's keys anywhere else.
OPENAI_API = "https://api.openai.com/v1"
PLATFORM_ADDRESS = "https://platform.openai.com"

CHECK_TIMEOUT_SECONDS = 10.0  # one request; the metadata read answers in well under this
CHECK_RETRIES = 1  # one more try for a rate limit, an overload or a dropped connection

# Read on the day below, on ``PRICES_PAGE``, for the standard service. A key whose
# project is set to priority processing pays more.
# Not in them: the tenth more that OpenAI asks where a project keeps its data in
# one region, and the higher prices of a request whose input passes 272,000
# tokens, which none here comes near: the most this service puts in one is a
# resume, a profile, an interview's messages and a posting, each held to a length.
PRICES_PAGE = Page("current prices", "https://developers.openai.com/api/docs/pricing")
PRICES_READ_ON = date(2026, 12, 24)
PRICES: Mapping[str, Price] = {
    MODEL: Price(
        input=Decimal("2"),
        cache_read=Decimal("0.10"),
        cache_write=Decimal("2.50"),  # for keeping them 30 minutes
        output=Decimal("10"),
    ),
}

# https://developers.openai.com/api/docs/guides/error-codes, read on 2026-12-24.
_NO_CREDIT = frozenset({"credit_balance_exhausted", "insufficient_quota"})
_SPEND_LIMIT = frozenset(
    {
        "organization_spend_limit_exceeded",
        "project_spend_limit_exceeded",
        "api_key_spend_limit_exceeded",
        "organization_usage_limit_exceeded",
    }
)
_OF_THE_KEY: Mapping[int, OfTheKey] = {401: "rejected", 403: "not-permitted"}
# A key limited to some permissions, without the one a request needs. OpenAI's documents
# do not give these words. They were read on 2026-12-25 in posts on its forum, where the
# error came as a 401 too, and where the code was null in some.
_MISSING_SCOPE = "missing_scope"
_MISSING_SCOPE_WORDS = "missing scopes"
# Two refusals that share the status of a key without permission and say nothing of
# the key: where this server stands, and what this one request asked for.
_COUNTRY_REFUSED = "unsupported_country_region_territory"
_COUNTRY_REFUSED_WORDS = "country, region, or territory not supported"
_REQUEST_REFUSED = "misalignment_policy_violation"
# The status of a reply that ended as it should. Its others are of one that was cancelled,
# that failed or that never finished, and may come with the half that was written.
_WHOLE = "completed"
# How a reply that came as a success can say that it failed for a while.
_REPLY_FAILED = {"server_error": "server-error", "rate_limit_exceeded": "rate-limited"}


def _load_client() -> None:
    """Both, though a check needs OpenAI's alone: LangChain's adds little to it."""
    import job_board.providers.openai_chat  # noqa: F401


def _errors() -> tuple[type[Exception], ...]:
    import openai

    return (openai.APIError, ReplyFailed, UnreadableReply)


def _client(
    key: str,
    base_url: str,
    timeout: httpx2.Timeout | float,
    max_retries: int,
    http_client: httpx2.AsyncClient | None = None,
) -> openai.AsyncOpenAI:
    """A client that sends the person's key and no other credential.

    An organization and a project that are not given are read from the
    environment, so their headers are taken off.
    """
    import openai

    headers = {"OpenAI-Organization": openai.Omit(), "OpenAI-Project": openai.Omit()}
    return openai.AsyncOpenAI(
        api_key=key,
        base_url=base_url,
        timeout=timeout,
        max_retries=max_retries,
        # The client accepts an Omit value here, which removes the header, though
        # its signature names only strings.
        default_headers=cast(Mapping[str, str], headers),
        http_client=http_client or openai.DefaultAsyncHttpxClient(follow_redirects=False),
    )


async def _ask_for_the_models_metadata(key: str, http_client: httpx2.AsyncClient | None) -> None:
    """OpenAI answers it only for a key that is real and allowed that model.

    It generates nothing, so it costs the key's owner nothing.
    """
    async with _client(
        key, OPENAI_API, CHECK_TIMEOUT_SECONDS, CHECK_RETRIES, http_client
    ) as client:
        await client.models.retrieve(MODEL)


def _country_refused(error: openai.APIStatusError) -> bool:
    """Judged by the address of the server that asked, so it says nothing of the key."""
    return error.status_code == 403 and (
        error.code == _COUNTRY_REFUSED or _COUNTRY_REFUSED_WORDS in error.message.lower()
    )


def _said_of_the_key(error: openai.APIStatusError) -> OfTheKey | None:
    """What OpenAI's own refusal of a key says; None for that of anything in front of its API.

    Its documents give no code for either refusal. Each error of its own is an object that
    has a ``code``, if only a null one, as its client declares it.
    """
    if not isinstance(error.body, dict) or "code" not in error.body:
        return None
    if error.status_code == 401 and (
        error.code == _MISSING_SCOPE or _MISSING_SCOPE_WORDS in error.message.lower()
    ):
        return "not-permitted"
    return _OF_THE_KEY.get(error.status_code)


def _key_refusal(error: Exception) -> KeyRefusal | None:
    import openai

    if isinstance(error, openai.APIStatusError):
        said = "country-refused" if _country_refused(error) else _said_of_the_key(error)
        if said is not None:
            return said
    if isinstance(error, openai.NotFoundError):
        return "model-not-found"
    return None


def _chat_model(key: str, limits: ChatLimits, base_url: str | None) -> BaseChatModel:
    """The chat model, on connections of its own, which ``close`` ends.

    LangChain would share one set between every model of the process, and one
    left open by an event loop that has ended would be handed to the next.
    """
    from job_board.providers.openai_chat import NamesItsFailures

    address = base_url or OPENAI_API
    timeout = httpx2.Timeout(limits.timeout_seconds, connect=CONNECT_SECONDS)
    client = _client(key, address, timeout, max_retries=0)
    return NamesItsFailures(
        model=MODEL,
        api_key=key,
        base_url=address,
        max_tokens=limits.max_tokens,
        reasoning_effort=limits.effort,
        max_retries=0,
        timeout=limits.timeout_seconds,
        # Named, since each has a default that the environment, or the package's own
        # reading of a request, may change.
        use_responses_api=True,
        output_version="responses/v1",
        # Nothing stored, so a later request cannot name what an earlier reply
        # thought: it brings it along, sealed by OpenAI.
        store=False,
        include=["reasoning.encrypted_content"],
        root_async_client=client,
        async_client=client.chat.completions,
    )


async def _close(chat: BaseChatModel) -> None:
    from job_board.providers.openai_chat import NamesItsFailures

    assert isinstance(chat, NamesItsFailures)
    await chat.root_async_client.close()


def _answering(
    chat: BaseChatModel, form: AnswerForm
) -> Runnable[LanguageModelInput, dict[str, Any]]:
    """Asked for as structured output, and read here.

    The package's own way raises for a reply that was cut off or declined, and
    the reply is lost with what it cost.

    What is asked this way is asked once: the next request opens with the same
    system message and goes on with something else. So only the mark on that
    message counts. The one OpenAI would add at the end would have the whole
    request billed as written to the cache, at more than the full price, and
    nothing would ever read it back.
    """
    function = convert_to_openai_function(form, strict=True)
    schema = {
        "type": "json_schema",
        "name": function["name"],
        "description": function["description"],
        "schema": function["parameters"],
        "strict": True,
    }
    return chat.bind(text={"format": schema}, prompt_cache_options={"mode": "explicit"}) | reading(
        form, _ending
    )


def _with_tools(
    chat: BaseChatModel, tools: Sequence[Tool]
) -> Runnable[LanguageModelInput, AIMessage]:
    """Not strict, said outright: left out, OpenAI makes a tool strict where its schema allows it.

    A strict tool's every field is required, so what a tool takes as optional
    would be something the model has to fill in.
    """
    return chat.bind_tools(tools, strict=False)


def _with_tools_not_to_call(
    chat: BaseChatModel, tools: Sequence[Tool]
) -> Runnable[LanguageModelInput, AIMessage]:
    return chat.bind_tools(tools, strict=False, tool_choice="none")


def _history(messages: Sequence[BaseMessage], saved_key: str) -> list[BaseMessage]:
    """What the model thought comes sealed, for the organization alone whose key it answered."""
    return prepared(messages, lambda reply: written_by(reply, "openai", saved_key))


def _cached_system(text: str) -> SystemMessage:
    """Its end is marked, as the end of what later requests open with.

    OpenAI marks the end of a request by itself, which serves a conversation. The
    page, read on 2026-12-24, puts these marks in developer messages:
    https://developers.openai.com/api/docs/guides/prompt-caching
    """
    block = {"type": "text", "text": text, "prompt_cache_breakpoint": {"mode": "explicit"}}
    return SystemMessage([block], additional_kwargs={"__openai_role__": "developer"})


def _ending(reply: AIMessage) -> Ending:
    content = reply.content if isinstance(reply.content, list) else []
    if any(isinstance(block, dict) and block.get("type") == "refusal" for block in content):
        return "declined"
    if reply.response_metadata.get("status", _WHOLE) == _WHOLE:
        return "cut-off" if only_broken_calls(reply) else "whole"
    details = reply.response_metadata.get("incomplete_details") or {}
    return "declined" if details.get("reason") == "content_filter" else "cut-off"


def _token_counts(usage: UsageMetadata) -> TokenCounts:
    """LangChain reports the input with the tokens read from the cache and written to it inside it.

    Those two are given beside it as well, so both are taken away from it here.
    Their names open with the service that answered, where it was not the usual one.
    """
    details: dict[str, Any] = {**usage.get("input_token_details", {})}
    read = sum(tokens for name, tokens in details.items() if name.endswith("cache_read"))
    written = sum(tokens for name, tokens in details.items() if name.endswith("cache_creation"))
    return TokenCounts(
        input=usage["input_tokens"] - read - written,
        cache_read=read,
        cache_write=written,
        output=usage["output_tokens"],
    )


def _failure_reason(error: Exception) -> tuple[str, KeyFailure | None]:
    import openai

    if isinstance(error, openai.APITimeoutError):  # a kind of connection error
        return "connection-error" if never_connected(error) else "timed-out", None
    if isinstance(error, openai.APIConnectionError):
        return "connection-error", None
    if isinstance(error, ReplyFailed):
        return _REPLY_FAILED.get(error.code) or refused(200, error.code), None
    if isinstance(error, UnreadableReply):
        return error.reason, None
    if not isinstance(error, openai.APIStatusError):
        return f"unexpected: {type(error).__name__}", None
    status = error.status_code
    if _country_refused(error):
        return "country-refused", None
    if status == 403 and error.code == _REQUEST_REFUSED:
        return refused(403, error.code), None
    if status in (401, 403):
        said = _said_of_the_key(error)
        return said or blocked(status), said
    if status == 404:
        # Most likely this app names a model OpenAI no longer serves, which is no
        # fault of the key: the key is left as it is and the operator is told.
        return "model-not-found", None
    if status == 408:
        return "timed-out", None
    if status == 429:
        if error.code in _NO_CREDIT or error.type in _NO_CREDIT:
            return "no-credit", "no-credit"
        # The limit lifts by itself, so the key is still a working one.
        return "spend-limit" if error.code in _SPEND_LIMIT else "rate-limited", None
    if status >= 500:
        return "server-error", None
    return refused(status, error.type, error.code), None


OPENAI = Provider(
    code="openai",
    name="OpenAI",
    api_key_words="an OpenAI API key",
    console="the OpenAI Platform",
    # As https://developers.openai.com/api/docs/guides/spend-limits links to them, read
    # on 2026-12-24.
    keys_page=Page("API keys page", f"{PLATFORM_ADDRESS}/api-keys"),
    turn_off_page=Page("API keys page", f"{PLATFORM_ADDRESS}/api-keys"),
    limits_page=Page("Limits page", f"{PLATFORM_ADDRESS}/settings/organization/limits"),
    usage_page=Page("Usage page", f"{PLATFORM_ADDRESS}/settings/organization/usage"),
    not_permitted_advice="",
    model=MODEL,
    model_name="GPT-6.2 Sol",
    slowest_tokens_per_second=25,  # assumed
    load_client=_load_client,
    ask_whether_the_key_works=_ask_for_the_models_metadata,
    key_refusal=_key_refusal,
    chat_model=_chat_model,
    close=_close,
    answering=_answering,
    with_tools=_with_tools,
    with_tools_not_to_call=_with_tools_not_to_call,
    history=_history,
    cached_system=_cached_system,
    ending=_ending,
    token_counts=_token_counts,
    prices=PRICES,
    prices_page=PRICES_PAGE,
    prices_read_on=PRICES_READ_ON,
    # "Approximately", says https://developers.openai.com/api/docs/concepts, read on
    # 2026-12-25
    characters_a_token=Decimal("4"),
    tool_tokens=0,  # it names no charge for them, and what they are is counted by its length
    reads_an_opening_back=True,
    errors=_errors,
    failure_reason=_failure_reason,
    refused_settings=(
        # The client adds these headers to every request, over all but the key's.
        RefusedSetting(
            "OPENAI_CUSTOM_HEADERS",
            "adds headers to every request to OpenAI, which could "
            "send another credential beside each person's own key; unset it",
            refused_when_empty=True,
        ),
        # LangChain's package builds a client that goes through it, wherever it is given none.
        RefusedSetting(
            "OPENAI_PROXY",
            "names a proxy, which could be handed every request to OpenAI and "
            "each person's own key with it; unset it",
            refused_when_empty=False,
        ),
        # What it writes has held no request since 3.76, and nothing promises that of the next.
        RefusedSetting(
            "OPENAI_LOG",
            "turns on the OpenAI library's own logging, which "
            "could write each person's resume, profile and answers, the postings and the "
            "model's replies to the log; unset it",
            refused_when_empty=False,
        ),
    ),
)
