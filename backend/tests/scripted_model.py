"""A fake chat model that calls tools, answering from a script and recording each request."""

import asyncio
import itertools
import json
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolCall
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from pydantic import Field

_CALL_IDS = itertools.count(1)


class Hold:
    """A script entry that holds its request until the test releases it, then answers ``reply``.

    ``reached`` is set once the request arrives, so a test can act while the
    run waits on the model.
    """

    def __init__(self, reply: AIMessage | BaseException) -> None:
        self.reply = reply
        self.reached = asyncio.Event()
        self.released = asyncio.Event()


class ScriptedModel(GenericFakeChatModel):
    """Answers each request with the next scripted reply, or raises it.

    Only the asynchronous call is scripted, since nothing makes another.
    ``requests`` holds the messages of each request, ``tool_lists`` the tool list
    of each binding, as JSON, and ``tool_choices`` which of them it let be called.
    ``key`` stands for the person's key, which the real model holds, so a test
    can look for it wherever the run keeps anything.
    """

    script: list[AIMessage | BaseException | Hold] = Field(default_factory=list)
    requests: list[list[BaseMessage]] = Field(default_factory=list)
    tool_lists: list[str] = Field(default_factory=list)
    tool_choices: list[object] = Field(default_factory=list)
    key: str = ""
    disable_streaming: bool = True

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: object = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        self.tool_lists.append(json.dumps(list(tools)))
        self.tool_choices.append(tool_choice)
        return self

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.requests.append(list(messages))
        reply = self.script.pop(0)
        if isinstance(reply, Hold):
            reply.reached.set()
            await reply.released.wait()
            reply = reply.reply
        if isinstance(reply, BaseException):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


class Openings:
    """The models a test's factory hands over, counted, to hold that a run closes its own."""

    def __init__(self) -> None:
        self.times = 0
        self.still_open = 0

    def of[Model](self, model: Model) -> AbstractAsyncContextManager[Model]:
        return _Opening(self, model)


class _Opening[Model](AbstractAsyncContextManager[Model]):
    """Written out, since an event loop that ends closes the generator nobody closed."""

    def __init__(self, openings: Openings, model: Model) -> None:
        self.openings = openings
        self.model = model

    async def __aenter__(self) -> Model:
        self.openings.times += 1
        self.openings.still_open += 1
        return self.model

    async def __aexit__(self, *_: object) -> None:
        self.openings.still_open -= 1


def scripted(*replies: AIMessage | BaseException | Hold, key: str = "") -> ScriptedModel:
    return ScriptedModel(messages=iter(()), script=list(replies), key=key)


def calling(*calls: tuple[str, dict[str, Any]], text: str = "") -> AIMessage:
    """A reply making these tool calls, each by its name and input, in order."""
    tool_calls = [
        ToolCall(name=name, args=args, id=f"toolu_{next(_CALL_IDS):06d}", type="tool_call")
        for name, args in calls
    ]
    return AIMessage(text, tool_calls=tool_calls)
