"""What this service needs of a model's provider, in no provider's own terms.

Each provider is one module beside this one, which alone knows its client and
gives one ``Provider``. Every place a new one is written is in
``docs/changing-the-code.md``, *Adding a model provider*.

Invariant: importing these modules loads no provider's client, which takes memory and
time. Every process that names the providers imports them all, and most use one or
none. So a module imports its client inside the functions that need it, and what
cannot be written without it, such as a class made from one of its own, goes in a
second module that they import.

Invariant: a person's key goes only to its own provider's address, set in the
provider's module over anything the environment says, as the request's only
credential, and never into a log line, a repr or an error's text.

Invariant: a chat model never sends a request twice. A retried call costs the
person twice, and each use has its own way to go on after a failure.

The form the callers write in is one a provider turns into its own:

- a tool is a dictionary of ``name``, ``description`` and ``input_schema``, the
  JSON schema of its input with every reference written out;
- a system prompt is one text, the same from request to request;
- an answer in a set form is asked for by a pydantic model or by a JSON schema
  with a ``title``;
- a mark that a caller puts in a message's ``additional_kwargs`` is never sent. A
  provider's module and LangChain's package for it keep things there that are.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

import httpx2
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.runnables import Runnable
from pydantic import BaseModel

from job_board.table_codes import KeyFailure, ProviderCode

# How a reply ended. ``cut-off``: at the token limit, or in a tool call that cannot be read.
Ending = Literal["whole", "cut-off", "declined"]
# ``country-refused`` says nothing of the key: nobody is served where this service stands.
KeyRefusal = Literal["rejected", "not-permitted", "model-not-found", "country-refused"]
# The two that say something of the key itself, and that a run marks it with.
OfTheKey = Literal["rejected", "not-permitted"]
Effort = Literal["low", "medium"]

# For reading a whole prompt before the first word of the reply, at any provider.
INPUT_READING_SECONDS = 30
# Apart from the reply's timeout, so that a host that cannot be reached fails in seconds.
# One that can connects in well under a second.
CONNECT_SECONDS = 5.0

type Tool = dict[str, Any]
type AnswerForm = type[BaseModel] | dict[str, Any]


class ReplyFailed(Exception):
    """A request answered as a success, with a reply that says it failed. Holds the code alone.

    Such a reply may be billed, as a refusal is not, though both can give one reason.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def only_broken_calls(reply: AIMessage) -> bool:
    """Whether a reply called tools and the input of none of its calls was whole.

    There is then no call to answer, and it counts as cut off. A broken call beside a
    whole one is answered instead, so that the model can make it again
    (``unread_calls`` of ``job_board.model_runs.tool_calls``).
    """
    return bool(reply.invalid_tool_calls) and not reply.tool_calls


@dataclass(frozen=True)
class Page:
    name: str
    address: str


@dataclass(frozen=True)
class ChatLimits:
    """What one use allows each of its requests."""

    max_tokens: int  # what the model thinks and what it writes, together
    effort: Effort
    timeout_seconds: float  # the longest wait for the reply; connecting has a short one of its own
    # For a process whose event loops come and go. A connection left open by a loop that has
    # ended is of no use to the next, which would be handed it where a provider's package
    # keeps one set of connections for the whole process. A chat model with connections of
    # its own ignores this.
    closes_connection: bool = False
    # Whether no later request goes on from this one, so that a provider paid to keep
    # what was read would keep it for nothing.
    asked_once: bool = False


@dataclass(frozen=True)
class TokenCounts:
    """What one reply came to. Each token is in one count alone, the one it is billed as."""

    input: int  # neither read from the cache nor written to it
    cache_read: int
    cache_write: int
    output: int  # what the model thought is in it


@dataclass(frozen=True)
class Price:
    """US dollars for a million tokens of each kind ``TokenCounts`` keeps apart."""

    input: Decimal
    cache_read: Decimal
    cache_write: Decimal
    output: Decimal


@dataclass(frozen=True)
class RefusedSetting:
    name: str
    why: str  # the end of the sentence logged, after the name
    refused_when_empty: bool


@dataclass(frozen=True)
class Provider:
    code: ProviderCode
    name: str  # as a sentence names it
    api_key_words: str  # a key of its own, with the article the name takes
    console: str  # where a person manages their account, as a sentence names it
    keys_page: Page  # where a person makes a key
    turn_off_page: Page  # where one is turned off, by the provider's documentation
    limits_page: Page
    usage_page: Page
    # What a person is told besides when a key may not use the model: empty unless this
    # provider refuses a sound key in the same way.
    not_permitted_advice: str

    # The one model asked for everything, which a key is checked against.
    model: str
    model_name: str  # as its own page calls it, for people
    # The slowest that a reply is assumed to come, with what the model thinks counted.
    slowest_tokens_per_second: int

    # Loads the provider's client and LangChain's for it. A check needs the first alone, to
    # which the second adds little.
    #
    # Whatever here needs the client loads it as well. This is for a caller who would
    # rather wait for that at a time of its own: before a limit starts, or beside an event
    # loop that others are waiting on.
    load_client: Callable[[], None]

    # Asks for something that only a key that may use the model is given, and that costs
    # nothing, since it generates nothing. Raises the client's error when it is refused.
    # The tests hand in the client's transport.
    confirm_key: Callable[[str, httpx2.AsyncClient | None], Awaitable[None]]
    # Of an error raised there: None when it says nothing of the key or of where this
    # service stands.
    key_refusal: Callable[[Exception], KeyRefusal | None]

    # The last is the address of a test's server, or None.
    chat_model: Callable[[str, ChatLimits, str | None], BaseChatModel]
    # Ends the connections of a chat model that has some of its own, in the event loop
    # that used it. The rest of the service goes through ``opened``.
    close: Callable[[BaseChatModel], Awaitable[None]]
    # That model answering in a set form. A reply gives ``raw``, the message as it
    # came, ``parsed``, and ``parsing_error`` where it could not be read, or was declined.
    # ``parsed`` can be half an answer with no error (``set_form``), so ask ``ending`` first.
    answering: Callable[[BaseChatModel, AnswerForm], Runnable[LanguageModelInput, dict[str, Any]]]
    with_tools: Callable[[BaseChatModel, Sequence[Tool]], Runnable[LanguageModelInput, AIMessage]]
    # Shown the same tools and free to call none of them, so what was said with
    # them still reads, and what is cached with them still holds.
    with_tools_only_shown: Callable[
        [BaseChatModel, Sequence[Tool]], Runnable[LanguageModelInput, AIMessage]
    ]
    # The conversation so far, whoever wrote its replies, as this provider takes it. The
    # second is the ``mark`` of the saved key it will be sent on: see ``history``.
    history: Callable[[Sequence[BaseMessage], str], list[BaseMessage]]
    # A system message that later requests opening with the same text read from the cache.
    cached_system: Callable[[str], SystemMessage]
    ending: Callable[[AIMessage], Ending]

    # What a reply reports of itself, as LangChain hands it over for this provider.
    token_counts: Callable[[UsageMetadata], TokenCounts]
    # A model that is no longer asked for stays while the usage answers still reach back
    # to a day it was used on.
    prices: Mapping[str, Price]
    prices_page: Page
    prices_read_on: date
    # For what a key is likely to be billed, before it is used: see
    # ``provider_choice/cost_estimates.py``.
    characters_a_token: Decimal  # of English
    tool_tokens: int  # what the provider adds to a request that shows tools
    # Whether it promises to read back, at its lower price, an opening it was just sent.
    reads_an_opening_back: bool

    # What the client raises for a request that failed, a lost connection included.
    # A function, since the classes come with the client.
    errors: Callable[[], tuple[type[Exception], ...]]
    failure_reason: Callable[[Exception], tuple[str, KeyFailure | None]]

    refused_settings: tuple[RefusedSetting, ...]

    @asynccontextmanager
    async def opened(
        self, key: str, limits: ChatLimits, base_url: str | None = None
    ) -> AsyncIterator[BaseChatModel]:
        """The caller opens, uses and leaves the model in one event loop. ``base_url`` is
        the address of a test's server.
        """
        chat = self.chat_model(key, limits, base_url)
        del key  # or an error raised while the model is used would carry it in this frame
        try:
            yield chat
        finally:
            await self.close(chat)

    def longest_reply(self, max_tokens: int) -> float:
        """The seconds a reply of all these tokens is waited for."""
        return max_tokens / self.slowest_tokens_per_second + INPUT_READING_SECONDS
