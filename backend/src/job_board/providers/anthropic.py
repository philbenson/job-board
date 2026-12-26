"""Anthropic: all that is its own but the class of its chat model, in ``anthropic_chat``.

Invariant: the key goes only to Anthropic's API, as the request's only
credential. The address is set here over anything the environment says. A chat
model is given the key only as ``api_key``, which LangChain keeps as a secret:
out of the model's repr and its serialized form, which every callback is
handed. The client would add headers from ``ANTHROPIC_CUSTOM_HEADERS`` over its
own, so nothing that calls a chat model starts while that variable is set.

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

from job_board.model_key.failure import KeyFailure
from job_board.providers.failed_requests import (
    UnreadableReply,
    blocked,
    never_connected,
    refused,
)
from job_board.providers.history import prepared, written_by
from job_board.providers.provider import (
    AnswerForm,
    ChatLimits,
    Ending,
    KeyRefusal,
    OfTheKey,
    Page,
    Price,
    Provider,
    RefusedSetting,
    TokenCounts,
    Tool,
    only_broken_calls,
)

if TYPE_CHECKING:
    import anthropic

# The one model asked for on a key of Anthropic's; a key that cannot use it is no use here.
MODEL = "claude-opus-5-5"
# Named here so that no environment variable can send people's keys anywhere else.
ANTHROPIC_API = "https://api.anthropic.com"
CONSOLE_ADDRESS = "https://platform.claude.com"

CHECK_TIMEOUT_SECONDS = 10.0  # one request; the metadata read answers in well under this
CHECK_RETRIES = 1  # one more try for a rate limit, an overload or a dropped connection

# Thinking is always on, and counts toward the token limit; once an effort is set
# the library would ask for its summaries, which nothing reads and which would
# carry text drawn from the person's profile, resume and answers through every
# callback. Leaving them out changes only what is returned, not what is thought
# or billed.
THINKING = {"type": "adaptive", "display": "omitted"}
CACHED = {"type": "ephemeral"}  # five minutes, renewed by each request that reads it
CUT_OFF = "max_tokens"  # the stop reason of a reply that reached the token limit
DECLINED = "refusal"  # the stop reason of a reply the model declined to go on with

# Read on the day below, on ``PRICES_PAGE``. Not in them: the tenth more that Anthropic
# asks for every token of a workspace that keeps its requests in the United States.
PRICES_PAGE = Page("current prices", f"{CONSOLE_ADDRESS}/docs/en/about-claude/pricing")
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
# The type each refusal of a key has, by its status:
# https://platform.claude.com/docs/en/api/errors, read on 2026-12-25.
_OF_THE_KEY: Mapping[tuple[int, str | None], OfTheKey] = {
    (401, "authentication_error"): "rejected",
    (403, "permission_error"): "not-permitted",
}
_UNPAID = "billing_error"  # the type of its 402, on the same page
# A reply that says how long each write is kept leaves the first of these at zero
# and gives the others; one that does not gives the first alone.
_CACHE_WRITES = ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")

# How the message of a 400 opens when the account's prepaid balance is empty, and
# when a spending limit its owner set is reached, on the whole account or on the
# key's workspace. Anthropic's page on rate limits gives the words of the two
# limits (read on 2026-12-25) and no page gives those of an empty balance. None
# has a code, so if the wording changes they are read as a plain refusal again.
_EMPTY_BALANCE = "Your credit balance is too low"
_OWN_LIMIT_REACHED = (
    "You have reached your specified API usage limits",
    "You have reached your specified workspace API usage limits",
)
# The code of the 429 an account gets for the rest of the month once it has spent the
# most its usage tier allows (read on 2026-12-25). Its type is that of a rate limit,
# which passes in a minute.
_TIER_CAP_REACHED = "enforced_spend_limit_reached"


def _load_client() -> None:
    """Both, though a check needs Anthropic's alone: LangChain's adds little to it."""
    import job_board.providers.anthropic_chat  # noqa: F401


def _errors() -> tuple[type[Exception], ...]:
    import anthropic

    return (anthropic.APIError, UnreadableReply)


def _only_this_key(key: str) -> Mapping[str, str]:
    """Headers that carry the person's key and no other credential.

    The headers given to the client here win over those
    ``ANTHROPIC_CUSTOM_HEADERS`` adds, so the key and the removal of
    ``X-Api-Key`` hold whatever the environment says. They are set on the client
    rather than on the request: the client logs a request's own headers at debug
    level, and the key must never reach a log.
    """
    import anthropic

    # The client accepts an Omit value here, which removes the header, though
    # its signature names only strings.
    return cast(
        Mapping[str, str], {"Authorization": f"Bearer {key}", "X-Api-Key": anthropic.Omit()}
    )


async def _ask_for_the_models_metadata(key: str, http_client: httpx2.AsyncClient | None) -> None:
    """Anthropic answers it only for a key that is real and allowed that model.

    It generates nothing, so it costs the key's owner nothing.
    """
    import anthropic

    async with anthropic.AsyncAnthropic(
        api_key=key,
        base_url=ANTHROPIC_API,
        timeout=CHECK_TIMEOUT_SECONDS,
        max_retries=CHECK_RETRIES,
        default_headers=_only_this_key(key),
        http_client=http_client,
    ) as client:
        await client.models.retrieve(MODEL)


def _said_of_the_key(error: anthropic.APIStatusError) -> OfTheKey | None:
    """What Anthropic's own refusal of a key says; None for that of anything in front of its API."""
    return _OF_THE_KEY.get((error.status_code, error.type))


def _key_refusal(error: Exception) -> KeyRefusal | None:
    import anthropic

    if isinstance(error, anthropic.APIStatusError):
        said = _said_of_the_key(error)
        if said is not None:
            return said
    if isinstance(error, anthropic.NotFoundError):
        return "model-not-found"
    return None


def _chat_model(key: str, limits: ChatLimits, base_url: str | None) -> BaseChatModel:
    from job_board.providers.anthropic_chat import ConnectsSoon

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


async def _close(chat: BaseChatModel) -> None:
    """Nothing of its own to end: LangChain keeps one set of connections for every model."""


def _answering(
    chat: BaseChatModel, form: AnswerForm
) -> Runnable[LanguageModelInput, dict[str, Any]]:
    """As structured output, since the model refuses a forced tool call (read on 2026-12-25)."""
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


def _history(messages: Sequence[BaseMessage], saved_key: str) -> list[BaseMessage]:
    """Its own replies whole, whichever of its keys they were made for."""
    return prepared(messages, lambda reply: written_by(reply, "anthropic"))


def _cached_system(text: str) -> SystemMessage:
    """One block, marked: past the model's shortest length it is cached, below it nothing is."""
    return SystemMessage([{"type": "text", "text": text, "cache_control": CACHED}])


def _ending(reply: AIMessage) -> Ending:
    stop_reason = reply.response_metadata.get("stop_reason")
    if stop_reason == DECLINED:
        return "declined"
    return "cut-off" if stop_reason == CUT_OFF or only_broken_calls(reply) else "whole"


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


def _failure_reason(error: Exception) -> tuple[str, KeyFailure | None]:
    import anthropic

    if isinstance(error, anthropic.APITimeoutError):  # a kind of connection error
        return "connection-error" if never_connected(error) else "timed-out", None
    if isinstance(error, anthropic.APIConnectionError):
        return "connection-error", None
    if isinstance(error, UnreadableReply):
        return error.reason, None
    if not isinstance(error, anthropic.APIStatusError):
        return f"unexpected: {type(error).__name__}", None
    status = error.status_code
    if status in (401, 403):
        said = _said_of_the_key(error)
        return said or blocked(status), said
    if status == 404:
        # Most likely this app names a model Anthropic no longer serves, which is no
        # fault of the key: the key is left as it is and the operator is told.
        return "model-not-found", None
    if status == 402:  # the SDK has no class of its own for it
        if error.type == _UNPAID:
            return "no-credit", "no-credit"
        return blocked(status), None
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
    return refused(status, error.type, error.error_code), None


ANTHROPIC = Provider(
    code="anthropic",
    name="Anthropic",
    api_key_words="an Anthropic API key",
    console="the Claude Console",
    keys_page=Page("API keys page", f"{CONSOLE_ADDRESS}/keys/api-keys"),
    turn_off_page=Page("API keys page", f"{CONSOLE_ADDRESS}/keys/api-keys"),
    limits_page=Page("Spend limits page", f"{CONSOLE_ADDRESS}/spending/spend-limits"),
    usage_page=Page("Usage page", f"{CONSOLE_ADDRESS}/spending/api-usage"),
    not_permitted_advice="",
    model=MODEL,
    model_name="Claude Opus 5.5",
    # Assumed: its pages on models compare speeds in words alone (read on 2026-12-25).
    slowest_tokens_per_second=25,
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
    # From https://platform.claude.com/docs/en/about-claude/glossary, read on 2026-12-25:
    # about 3.5 on models before 4.7, and about 30 percent more tokens for the same text
    # since.
    characters_a_token=Decimal("2.7"),
    tool_tokens=286,  # from the same page as the prices
    reads_an_opening_back=True,
    errors=_errors,
    failure_reason=_failure_reason,
    # The client's own OpenTelemetry spans do nothing while only opentelemetry-api is
    # installed; with an OpenTelemetry SDK added and their content mode set to "content",
    # they would carry the prompts, and that setting would belong here.
    refused_settings=(
        # The client adds these headers to every request, over its own. Only those
        # given to it win, and only a key's check gives it the two that carry a
        # credential (``_only_this_key``).
        RefusedSetting(
            "ANTHROPIC_CUSTOM_HEADERS",
            "adds headers to every request to Anthropic, which could "
            "send another credential beside each person's own key; unset it",
            refused_when_empty=True,
        ),
        # LangChain's package sends through it, wherever it is given none.
        RefusedSetting(
            "ANTHROPIC_PROXY",
            "names a proxy, which could be handed every request to Anthropic and "
            "each person's own key with it; unset it",
            refused_when_empty=False,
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
