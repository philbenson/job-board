"""The conversation so far, made ready to send to a provider that did not write all of it.

A person can save another key while an interview waits for an answer. A reply holds more
than its words and its tool calls: what the model thought, signed or sealed, and ids,
which only the one that made it can read. OpenAI and Google may refuse them from another
key, and would then refuse the same conversation at every attempt after it.

So a reply goes back whole only to the provider that made it, and to OpenAI and Google
only on the saved key that it was made on. Otherwise it goes as its words and its tool
calls, and so does one of the service's own lines, which names no provider.

A tool call whose input was not whole JSON goes back as a call with an empty input, and
only when it got a result: OpenAI refuses a conversation that holds a call without one,
or a result without its call.
"""

from collections.abc import Callable, Sequence, Set

from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage

_SAVED_KEY = "saved_key"


def noted(reply: AIMessage, saved_key: str) -> AIMessage:
    """``saved_key`` is a word that says nothing of the key itself."""
    metadata = {**reply.response_metadata, _SAVED_KEY: saved_key}
    return reply.model_copy(update={"response_metadata": metadata})


def written_by(reply: AIMessage, maker: str, saved_key: str | None = None) -> bool:
    """``maker`` is as LangChain's package names it."""
    metadata = reply.response_metadata
    return metadata.get("model_provider") == maker and (
        saved_key is None or metadata.get(_SAVED_KEY) == saved_key
    )


def _emptied(reply: AIMessage, answered: Set[str]) -> list[ToolCall]:
    return [
        ToolCall(name=call["name"], args={}, id=call["id"])
        for call in reply.invalid_tool_calls
        if call["name"] is not None and call["id"] in answered
    ]


def prepared(
    messages: Sequence[BaseMessage], goes_back_whole: Callable[[AIMessage], bool]
) -> list[BaseMessage]:
    """A reply that cannot go back whole is made anew: what was saved is left as it was."""
    answered = {message.tool_call_id for message in messages if isinstance(message, ToolMessage)}
    return [
        AIMessage(
            # A line break beside a call is no words, and Anthropic refuses a text of nothing else.
            message.text if message.text.strip() else "",
            tool_calls=[*message.tool_calls, *_emptied(message, answered)],
        )
        if isinstance(message, AIMessage)
        and (message.invalid_tool_calls or not goes_back_whole(message))
        else message
        for message in messages
    ]
