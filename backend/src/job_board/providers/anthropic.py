"""Anthropic: the one module that knows its client and LangChain's for it.

Invariant: the key goes only to Anthropic's API, as the request's only
credential. The address is set here over anything the environment says. A chat
model is given the key only as ``api_key``, which LangChain keeps as a secret:
out of the model's repr and its serialized form, which every callback is
handed. The client would add headers from ``ANTHROPIC_CUSTOM_HEADERS`` over its
own, so nothing that calls a chat model starts while that variable is set.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from functools import cached_property
from typing import Any, cast

import anthropic
import httpx2
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.runnables import Runnable

from job_board.model_key.failure import KeyFailure
from job_board.providers.provider import (
    AnswerForm,
    ChatLimits,
    Ending,
    KeyRefusal,
    Page,
    Price,
    Provider,
    RefusedSetting,
    TokenCounts,
    Tool,
)

MODEL = "claude-opus-5-5"  # the model the app runs; a key that cannot use it is no use here
# Named here so that no environment variable can send people's keys anywhere else.
ANTHROPIC_API = "https://api.anthropic.com"
CONSOLE_ADDRESS = "https://platform.claude.com"

CHECK_TIMEOUT_SECONDS = 10.0  # one request; the metadata read answers in well under this
CHECK_RETRIES = 1  # one more try for a rate limit, an overload or a dropped connection
# A host that cannot be reached fails the run in seconds rather than after the
# whole reply's timeout; one that can connects in well under a second.
CONNECT_SECONDS = 5.0

# Thinking is always on, and counts toward the token limit; once an effort is set
# the library would ask for its summaries, which nothing reads and which would
# carry text drawn from the person's profile, resume and answers through every
# callback. Leaving them out changes only what is returned, not what is thought
# or billed.
THINKING = {"type": "adaptive", "display": "omitted"}
CACHED = {"type": "ephemeral"}  # five minutes, renewed by each request that reads it
CUT_OFF = "max_tokens"  # the stop reason of a reply that reached the token limit
DECLINED = "refusal"  # the stop reason of a reply the model declined to go on with

# https://platform.claude.com/docs/en/about-claude/pricing, read on the day below.
# ``frontend/src/components/keyCosts.ts`` has the same prices for what a key is
# likely to cost, and its test, which reads this file, fails while the two differ.
# Not in them: the tenth more that Anthropic asks for every token of a workspace
# that keeps its requests in the United States.
PRICES_READ_ON = date(2026, 12, 24)
PRICES: Mapping[str, Price] = {
    "claude-opus-5-5": Price(
        input=Decimal("4"),
        cache_read=Decimal("0.20"),
        # For keeping them five minutes, as ``CACHED`` asks. An hour costs more.
        cache_write=Decimal("5"),
        output=Decimal("20"),
    ),
}
# A reply that says how long each write is kept leaves the first of these at zero
# and gives the others; one that does not gives the first alone.
_CACHE_WRITES = ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")

# An error body's type or code is named only when it looks like one; its message never.
_CODE = re.compile(r"[a-z0-9_]{1,64}")
# How the message of a 400 opens when the account's prepaid balance is empty, and
# when a spending limit its owner set is reached, on the whole account or on the
# key's workspace. Anthropic documents no code for any, so if the wording changes
# they are read as a plain refusal again.
_EMPTY_BALANCE = "Your credit balance is too low"
_OWN_LIMIT_REACHED = (
    "You have reached your specified API usage limits",
    "You have reached your specified workspace API usage limits",
)
# The code of the 429 an account gets for the rest of the month once it has spent the
# most its usage tier allows. Its type is that of a rate limit, which passes in a minute.
_TIER_CAP_REACHED = "enforced_spend_limit_reached"


def _only_this_key(key: str) -> Mapping[str, str]:
    """Headers that carry the person's key and no other credential.

    The client's own headers win over those ``ANTHROPIC_CUSTOM_HEADERS`` adds, so
    the key and the removal of ``X-Api-Key`` hold whatever the environment says.
    They are set on the client rather than on the request: the client logs a
    request's own headers at debug level, and the key must never reach a log.
    """
    # The client accepts an Omit value here, which removes the header, though
    # its signature names only strings.
    return cast(
        Mapping[str, str], {"Authorization": f"Bearer {key}", "X-Api-Key": anthropic.Omit()}
    )


async def _ask_for_the_models_metadata(key: str, http_client: httpx2.AsyncClient | None) -> None:
    """Anthropic answers it only for a key that is real and allowed that model.

    It generates nothing, so it costs the key's owner nothing.
    """
    async with anthropic.AsyncAnthropic(
        api_key=key,
        base_url=ANTHROPIC_API,
        timeout=CHECK_TIMEOUT_SECONDS,
        max_retries=CHECK_RETRIES,
        default_headers=_only_this_key(key),
        http_client=http_client,
    ) as client:
        await client.models.retrieve(MODEL)


def _key_refusal(error: Exception) -> KeyRefusal | None:
    if isinstance(error, anthropic.AuthenticationError):
        return "rejected"
    if isinstance(error, anthropic.PermissionDeniedError):
        return "not-permitted"
    if isinstance(error, anthropic.NotFoundError):
        return "model-not-found"
    return None


class ConnectsSoon(ChatAnthropic):
    """LangChain's Claude, its requests connecting within ``CONNECT_SECONDS``.

    LangChain takes the timeout as one number, which the client applies to
    connecting as much as to reading. Each client here is LangChain's own,
    copied with the two set apart, so it keeps LangChain's shared connections.
    """

    @property
    def _request_timeout(self) -> anthropic.Timeout:
        return anthropic.Timeout(self.default_request_timeout, connect=CONNECT_SECONDS)

    @cached_property
    def _client(self) -> anthropic.Client:
        return super()._client.with_options(timeout=self._request_timeout)

    @cached_property
    def _async_client(self) -> anthropic.AsyncClient:
        return super()._async_client.with_options(timeout=self._request_timeout)


def _chat_model(key: str, limits: ChatLimits, base_url: str | None) -> BaseChatModel:
    return ConnectsSoon(
        model=MODEL,
        api_key=key,
        base_url=base_url or ANTHROPIC_API,
        max_tokens=limits.max_tokens,
        effort=limits.effort,
        thinking=THINKING,
        max_retries=0,
        timeout=limits.timeout_seconds,
        default_headers={"Connection": "close"} if limits.closes_connection else None,
    )


def _answering(
    chat: BaseChatModel, form: AnswerForm
) -> Runnable[LanguageModelInput, dict[str, Any]]:
    """As structured output rather than a forced tool call, which the model does not support."""
    answering = chat.with_structured_output(form, method="json_schema", include_raw=True)
    return cast(Runnable[LanguageModelInput, dict[str, Any]], answering)


def _with_tools(
    chat: BaseChatModel, tools: Sequence[Tool]
) -> Runnable[LanguageModelInput, AIMessage]:
    """The tools go as they are written: the form the callers write is Anthropic's own."""
    return chat.bind_tools(tools)


def _with_tools_not_to_call(
    chat: BaseChatModel, tools: Sequence[Tool]
) -> Runnable[LanguageModelInput, AIMessage]:
    # A dictionary, since LangChain takes the word alone for the name of a tool to force.
    return chat.bind_tools(tools, tool_choice=cast(Any, {"type": "none"}))


def _cached_system(text: str) -> SystemMessage:
    """One block, marked: past the model's shortest length it is cached, below it nothing is."""
    return SystemMessage([{"type": "text", "text": text, "cache_control": CACHED}])


def _ending(reply: AIMessage) -> Ending:
    stop_reason = reply.response_metadata.get("stop_reason")
    if stop_reason == CUT_OFF:
        return "cut-off"
    return "declined" if stop_reason == DECLINED else "whole"


def _token_counts(usage: UsageMetadata) -> TokenCounts:
    """LangChain reports the input with the tokens read from the cache and written to it inside it.

    Those two are given beside it as well, so both are taken away from it here.
    """
    details: dict[str, Any] = {**usage.get("input_token_details", {})}
    read = details.get("cache_read", 0)
    written = sum(details.get(kind, 0) for kind in _CACHE_WRITES)
    return TokenCounts(
        input=usage["input_tokens"] - read - written,
        cache_read=read,
        cache_write=written,
        output=usage["output_tokens"],
    )


def _never_connected(error: BaseException) -> bool:
    """Whether the request ran out of time before it had a connection to go out on.

    The client reports that and a slow reply as one kind of error, and LangChain
    wraps it in its own: only the error at the bottom tells the two apart.
    """
    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, httpx2.ConnectTimeout):
        cause = cause.__cause__
    return cause is not None


def _failure_reason(error: Exception) -> tuple[str, KeyFailure | None]:
    if isinstance(error, anthropic.APITimeoutError):  # a kind of connection error
        return "connection-error" if _never_connected(error) else "timed-out", None
    if isinstance(error, anthropic.APIConnectionError):
        return "connection-error", None
    if not isinstance(error, anthropic.APIStatusError):
        return f"unexpected: {type(error).__name__}", None
    status = error.status_code
    if status == 401:
        return "rejected", "rejected"
    if status == 403:
        return "not-permitted", "not-permitted"
    if status == 404:
        # Most likely this app names a model Anthropic no longer serves, which is no
        # fault of the key: the key is left as it is and the operator is told.
        return "model-not-found", None
    if status == 402:  # the SDK has no class of its own for it
        return "no-credit", "no-credit"
    if status == 408:
        return "timed-out", None
    if status == 429:
        capped = error.error_code == _TIER_CAP_REACHED
        return "spend-limit" if capped else "rate-limited", None
    if status >= 500:
        return "server-error", None
    if status == 400 and isinstance(error.api_message, str):  # as the body gave it, if it did
        if error.api_message.startswith(_EMPTY_BALANCE):
            return "no-credit", "no-credit"
        if error.api_message.startswith(_OWN_LIMIT_REACHED):
            return "spend-limit", None  # it lifts by itself, so the key is still a working one
    codes = [code for code in (error.type, error.error_code) if code and _CODE.fullmatch(code)]
    return f"refused-{status}" + (f" ({', '.join(codes)})" if codes else ""), None


ANTHROPIC = Provider(
    code="anthropic",
    name="Anthropic",
    api_key_words="an Anthropic API key",
    console="the Claude Console",
    keys_page=Page("API keys page", f"{CONSOLE_ADDRESS}/keys/api-keys"),
    limits_page=Page("Spend limits page", f"{CONSOLE_ADDRESS}/spending/spend-limits"),
    usage_page=Page("Usage page", f"{CONSOLE_ADDRESS}/spending/api-usage"),
    model=MODEL,
    ask_whether_the_key_works=_ask_for_the_models_metadata,
    key_refusal=_key_refusal,
    chat_model=_chat_model,
    answering=_answering,
    with_tools=_with_tools,
    with_tools_not_to_call=_with_tools_not_to_call,
    cached_system=_cached_system,
    ending=_ending,
    token_counts=_token_counts,
    prices=PRICES,
    prices_read_on=PRICES_READ_ON,
    errors=(anthropic.APIError,),
    failure_reason=_failure_reason,
    # The client's own OpenTelemetry spans do nothing while only opentelemetry-api is
    # installed; with an OpenTelemetry SDK added and their content mode set to "content",
    # they would carry the prompts, and that setting would belong here.
    refused_settings=(
        # The client adds these headers to every request, over its own.
        RefusedSetting(
            "ANTHROPIC_CUSTOM_HEADERS",
            "adds headers to every request to Anthropic, which could "
            "send another credential beside each person's own key; unset it",
            refused_when_empty=True,
        ),
        # At debug, it writes every request's whole body.
        RefusedSetting(
            "ANTHROPIC_LOG",
            "turns on the Anthropic library's own logging, which "
            "would write each person's resume, profile and answers, the postings and the "
            "model's replies to the log; unset it",
            refused_when_empty=False,
        ),
    ),
)
