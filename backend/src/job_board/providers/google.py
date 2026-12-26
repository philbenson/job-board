"""Google: all that is its own.

Invariant: the key goes only to the Gemini API, in a header, as the request's
only credential. The address is set here over anything the environment says, and
no redirect from it is followed. ``vertexai=False`` is said wherever a client or a
model is made, since the environment could turn either to Vertex AI, of Google's
cloud: LangChain's package, turned that way, writes the key into the process's
environment, where another person's request would find it. Told so, the package
still does not tell the client it builds, which then asks at Vertex AI's paths,
at the address set here, and is not answered: so the settings that turn it are
refused. A chat model is given the key as ``api_key``, which LangChain keeps as a
secret, and hands it to a client that prints as no more than its class.

Its client and LangChain's for it are imported by the functions that need them,
as ``provider`` asks.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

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
    TokenCounts,
    Tool,
    only_broken_calls,
)
from job_board.providers.set_form import reading

if TYPE_CHECKING:
    from google.genai import errors, types

# Chosen on 2026-12-24: https://aistudio.google.com/docs/models/gemini-4-neon
# It answers no key without billing, and that is a reason for it: what is sent to
# Google without billing may be read by people and used to improve its products,
# and a resume is sent. Another model's name has to be read by LangChain's package
# as one of Gemini 3 or later, from the digits after ``gemini-``: it leaves out of
# any other's requests the signatures that the newer ones ask for.
MODEL = "gemini-4-neon"
# Named here so that no environment variable can send people's keys anywhere else.
GOOGLE_API = "https://generativelanguage.googleapis.com"
API_VERSION = "v1beta"
STUDIO_ADDRESS = "https://aistudio.google.com"

CHECK_TIMEOUT_SECONDS = 10.0  # one request; the metadata read answers in well under this
# Never more: the client logs the whole of an error before it tries again, and
# Google's may quote the key. So a check is not tried again, as others are.
ONE_ATTEMPT = 1

# Read on the day below, on ``PRICES_PAGE``, for paid use at the standard service. A
# longer prompt costs no more for each token.
PRICES_PAGE = Page("current prices", f"{STUDIO_ADDRESS}/docs/pricing")
PRICES_READ_ON = date(2026, 12, 24)
PRICES: Mapping[str, Price] = {
    MODEL: Price(
        input=Decimal("3"),
        cache_read=Decimal("0.15"),
        # Google charges 1.25 times the input for these from 2027-01-12, and its
        # client reports no count of them. So they are counted as plain input. From
        # that day a brief and a tailored resume, which have none written, still cost
        # what is said here, and an interview, a question or a long rating a little more.
        cache_write=Decimal("0"),
        output=Decimal("15"),
    ),
}

# https://aistudio.google.com/api-reference/generate-content, read on 2026-12-24. Any
# other reason that is not STOP is of a reply that is not whole, without the model
# having declined: one at the token limit, or a tool called with what cannot be read.
_WHOLE = "STOP"
_DECLINED = frozenset(
    {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "ESCALATION",
        "PUP_LIMITED_DISABLED",
    }
)
_NOT_A_KEY = "API_KEY_INVALID"  # the reason given with a 400, for a key that is none
# The word each other refusal of a key has with its status.
_OF_THE_KEY: Mapping[tuple[int, str | None], OfTheKey] = {
    (401, "UNAUTHENTICATED"): "rejected",
    (403, "PERMISSION_DENIED"): "not-permitted",
}
# The words that may come with a 402, for prepaid credit that is used up. Google documents
# the 402 and no word for it (https://aistudio.google.com/docs/api-errors, read on
# 2026-12-25): the first is its word for any limit reached, the second the 402's own name.
# With another word a 402 is taken for one of something in front of the API, and the key
# keeps no mark.
_UNPAID = frozenset({"RESOURCE_EXHAUSTED", "PAYMENT_REQUIRED"})
# The status of a 400 for a project that has no billing where the free tier is not
# served, and of one for a country that Google does not serve at all, which is
# judged by where this server stands. Only the message tells them apart, and Google
# documents the first one's alone (https://aistudio.google.com/docs/api-errors,
# read on 2026-12-25).
_BILLING_OR_COUNTRY = "FAILED_PRECONDITION"
# As people have reported the message, since Google documents none (read on 2026-12-25).
# Were it to change, the check of a key would say that Google did not confirm the key, and
# a run that it may be the billing or the country.
_COUNTRY_REFUSED_WORDS = "location is not supported"
# Google answers 403 for a key that may not use the model, and for a sound key whose
# project has an unpaid balance, or no billing set up where the free tier is not open to
# it: that key works once its project's billing is put right. It documents no code that
# tells all of these apart, so a person is told of each. The check of a key may not show
# the last two, since what it reads is answered without a look at billing.
# https://aistudio.google.com/docs/api-errors and
# https://aistudio.google.com/docs/troubleshooting#project-unavailable, read on 2026-12-25
_KEY_OR_BILLING = (
    "The cause may be the key, or the billing of its project: none set up, or an unpaid "
    "balance. If Google's Billing page shows either, put it right there and save the same key "
    "again: a new key of that project would be refused too. If it shows neither, make another "
    "key."
)


def _load_client() -> None:
    """Both, though a check needs Google's alone: LangChain's adds little to it."""
    import job_board.providers.google_chat  # noqa: F401


def _errors() -> tuple[type[Exception], ...]:
    from job_board.providers.google_chat import ERRORS

    return (*ERRORS, UnreadableReply)


async def _ask_for_the_models_metadata(key: str, http_client: httpx2.AsyncClient | None) -> None:
    """Google answers it only for a key that is real and allowed that model.

    It generates nothing, so it costs the key's owner nothing. It says nothing of
    billing, without which the model answers no request.
    """
    from google import genai
    from google.genai.types import HttpOptions, HttpRetryOptions

    options = HttpOptions(
        base_url=GOOGLE_API,
        api_version=API_VERSION,
        timeout=round(CHECK_TIMEOUT_SECONDS * 1000),
        retry_options=HttpRetryOptions(attempts=ONE_ATTEMPT),
        async_client_args={"follow_redirects": False},
        httpx_async_client=http_client,
    )
    client = genai.Client(vertexai=False, api_key=key, http_options=options)
    async with client.aio as asking:
        await asking.models.get(model=MODEL)


def _answered(error: BaseException) -> errors.APIError | None:
    """What Google's client made of the answer, under the error LangChain may have made of that."""
    from google.genai.errors import APIError

    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, APIError):
        cause = cause.__cause__
    return cause


def _reasons(error: errors.APIError) -> list[str]:
    """The codes an answer gives beside its status, in the details of its error."""
    body = error.details if isinstance(error.details, dict) else {}
    said = body.get("error")
    details = said.get("details") if isinstance(said, dict) else None
    return [
        detail["reason"]
        for detail in (details if isinstance(details, list) else [])
        if isinstance(detail, dict) and isinstance(detail.get("reason"), str)
    ]


def _said_of_the_key(error: errors.APIError) -> OfTheKey | None:
    """What Google's own refusal of a key says; None for that of anything in front of its API."""
    if error.code == 400 and _NOT_A_KEY in _reasons(error):
        return "rejected"
    return _OF_THE_KEY.get((error.code, error.status))


def _country_refused(error: errors.APIError) -> bool:
    """Judged by the address of the server that asked, so it says nothing of the key."""
    return (
        error.code == 400
        and error.status == _BILLING_OR_COUNTRY
        and _COUNTRY_REFUSED_WORDS in (error.message or "").lower()
    )


def _key_refusal(error: Exception) -> KeyRefusal | None:
    answered = _answered(error)
    if answered is None:
        return None
    said = _said_of_the_key(answered)
    if said is not None:
        return said
    if _country_refused(answered):
        return "country-refused"
    return "model-not-found" if answered.code == 404 else None


async def _connects_soon(request: httpx2.Request) -> None:
    """The client has one limit for every part of a request, the longest reply's."""
    request.extensions["timeout"]["connect"] = CONNECT_SECONDS


def _chat_model(key: str, limits: ChatLimits, base_url: str | None) -> BaseChatModel:
    """The chat model, on connections of its own, which ``close`` ends."""
    from job_board.providers.google_chat import NamesAnUnreadableReply

    return NamesAnUnreadableReply(
        model=MODEL,
        api_key=key,
        vertexai=False,
        base_url=base_url or GOOGLE_API,
        api_version=API_VERSION,
        # Said outright: the package gives one of its own to a model it does not know.
        temperature=None,
        max_tokens=limits.max_tokens,
        thinking_level=limits.effort,
        include_thoughts=False,  # nobody reads them
        # How many requests go out, and not how many more of them.
        max_retries=ONE_ATTEMPT,
        keeps_what_it_reads=not limits.asked_once,
        timeout=limits.timeout_seconds,
        client_args={"follow_redirects": False, "event_hooks": {"request": [_connects_soon]}},
    )


async def _close(chat: BaseChatModel) -> None:
    from job_board.providers.google_chat import NamesAnUnreadableReply

    assert isinstance(chat, NamesAnUnreadableReply)
    await chat.aclose()


def _answering(
    chat: BaseChatModel, form: AnswerForm
) -> Runnable[LanguageModelInput, dict[str, Any]]:
    """Asked for as structured output, and read by ``reading`` in
    ``job_board/providers/set_form.py``, as OpenAI's is.
    """
    schema = convert_to_openai_function(form)["parameters"]
    asked = chat.bind(response_mime_type="application/json", response_json_schema=schema)
    return asked | reading(form, _ending)


def _declared(tools: Sequence[Tool]) -> list[types.Tool]:
    """Each with its schema as it is written.

    The package's own way takes the limits off a number and a list and writes a
    warning for each schema that allows no other field, at every request.
    """
    from google.genai import types

    declarations = [
        types.FunctionDeclaration(
            name=tool["name"],
            description=tool["description"],
            parameters_json_schema=tool["input_schema"],
        )
        for tool in tools
    ]
    return [types.Tool(function_declarations=declarations)]


def _with_tools(
    chat: BaseChatModel, tools: Sequence[Tool]
) -> Runnable[LanguageModelInput, AIMessage]:
    return chat.bind(tools=_declared(tools))


def _with_tools_not_to_call(
    chat: BaseChatModel, tools: Sequence[Tool]
) -> Runnable[LanguageModelInput, AIMessage]:
    return chat.bind(tools=_declared(tools), tool_choice="none")


def _history(messages: Sequence[BaseMessage], saved_key: str) -> list[BaseMessage]:
    """Google does not say whether another key's signatures are taken (read on
    2026-12-25), so none is sent.

    A call without one is refused in the turn that is going on, and LangChain's
    package puts in its place the words that Google gives for that.
    """
    return prepared(messages, lambda reply: written_by(reply, "google_genai", saved_key))


def _cached_system(text: str) -> SystemMessage:
    """As it is: Google keeps the opening of a long prompt without being asked to."""
    return SystemMessage(text)


def _ending(reply: AIMessage) -> Ending:
    """A prompt that Google blocked has no reply, and so no reason that it ended for.

    LangChain gives an empty message for it, without the tokens Google reports. It
    bills none for one: https://aistudio.google.com/docs/billing, read on 2026-12-24.
    """
    reason = reply.response_metadata.get("finish_reason")
    blocked = reason is None and reply.response_metadata.get("prompt_feedback") is not None
    if blocked or reason in _DECLINED:
        return "declined"
    unfinished = reason is not None and reason != _WHOLE
    return "cut-off" if unfinished or only_broken_calls(reply) else "whole"


def _token_counts(usage: UsageMetadata) -> TokenCounts:
    """LangChain reports the input with the tokens read from the cache inside it, and beside it."""
    read = usage.get("input_token_details", {}).get("cache_read", 0)
    return TokenCounts(
        input=usage["input_tokens"] - read,
        cache_read=read,
        cache_write=0,
        output=usage["output_tokens"],
    )


def _failure_reason(error: Exception) -> tuple[str, KeyFailure | None]:
    if isinstance(error, httpx2.TimeoutException):
        return "connection-error" if never_connected(error) else "timed-out", None
    if isinstance(error, httpx2.RequestError):
        return "connection-error", None
    if isinstance(error, UnreadableReply):
        return error.reason, None
    answered = _answered(error)
    if answered is None:
        return f"unexpected: {type(error).__name__}", None
    status, named = answered.code, answered.status
    said = _said_of_the_key(answered)
    if said is not None:
        return said, said
    if status in (401, 403):
        return blocked(status), None
    if _country_refused(answered):
        return "country-refused", None
    if status == 400 and named == _BILLING_OR_COUNTRY:
        return "billing-or-country", None
    if status == 402:
        if named in _UNPAID:
            return "no-credit", "no-credit"
        return blocked(status), None
    if status == 404:
        # Most likely this app names a model Google no longer serves, which is no
        # fault of the key: the key is left as it is and the operator is told.
        return "model-not-found", None
    if status in (408, 504):  # the second for the limit the client sends with a request
        return "timed-out", None
    if status == 429:
        return "rate-limited", None
    if status >= 500:
        return "server-error", None
    codes = [code.lower() for code in (named, *_reasons(answered)) if isinstance(code, str)]
    return refused(status, *codes), None


GOOGLE = Provider(
    code="google",
    name="Google",
    api_key_words="a Gemini API key",
    console="Google AI Studio",
    # As https://aistudio.google.com/docs/api-key and https://aistudio.google.com/docs/billing
    # link to them, read on 2026-12-24.
    keys_page=Page("API keys page", f"{STUDIO_ADDRESS}/api-keys"),
    turn_off_page=Page("credentials page", "https://console.cloud.google.com/apis/credentials"),
    limits_page=Page("Spend page", f"{STUDIO_ADDRESS}/spend"),
    usage_page=Page("Usage page", f"{STUDIO_ADDRESS}/usage"),
    not_permitted_advice=_KEY_OR_BILLING,
    model=MODEL,
    model_name="Gemini Neon",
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
    # From https://aistudio.google.com/docs/tokens, read on 2026-12-25
    characters_a_token=Decimal("4"),
    tool_tokens=0,  # it names no charge for them, and what they are is counted by its length
    # It keeps one where it can and promises none:
    # https://aistudio.google.com/docs/caching, read on 2026-12-25
    reads_an_opening_back=False,
    errors=_errors,
    failure_reason=_failure_reason,
    refused_settings=(
        # At "record" the client writes each request and its answer to files in the folder
        # GOOGLE_GENAI_REPLAYS_DIRECTORY names, and at "replay" it answers out of them.
        RefusedSetting(
            "GOOGLE_GENAI_CLIENT_MODE",
            "has Google's library keep requests in files, which would hold each person's "
            "resume, profile and answers, the postings and the model's replies; unset it",
            refused_when_empty=False,
        ),
        # Neither is read for what is asked here, but by the part of the client that
        # Google moves its users to.
        RefusedSetting(
            "GOOGLE_GENAI_DEFAULT_HEADERS",
            "adds headers to requests to Google, which could "
            "send another credential beside each person's own key; unset it",
            refused_when_empty=False,
        ),
        RefusedSetting(
            "GOOGLE_GENAI_DEBUG",
            "turns on the Google library's own logging, which "
            "would write each person's resume, profile and answers, the postings and the "
            "model's replies to the log; unset it",
            refused_when_empty=False,
        ),
        # The other client raises failures of its own, which nothing here would know as
        # Google's: they would be logged with all that led to them.
        RefusedSetting(
            "GOOGLE_GENAI_HTTP_CLIENT",
            "has Google's library send requests by another client, whose "
            "failures this service does not know from its own faults; unset it",
            refused_when_empty=False,
        ),
        # LangChain's package does not tell the client it builds which service to ask, and
        # the client then goes by these.
        *(
            RefusedSetting(
                name,
                "has Google's library ask another of Google's services, which answers "
                "no key that a person saves here; unset it",
                refused_when_empty=False,
            )
            for name in ("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE")
        ),
    ),
)
