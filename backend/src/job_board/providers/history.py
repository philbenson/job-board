"""The conversation so far, made ready to send to a provider that did not write all of it.

A person can save another key while an interview waits for an answer, of the same
provider or of another. A reply holds more than its words and its tool calls:
what the model thought, signed or sealed, and ids, which only the one that made
it can read. OpenAI and Google may refuse them from another key, and would then
refuse the same conversation at every attempt after it.

So a reply goes back whole only to the provider, and where that matters to the
saved key, that made it. To any other it goes as its words and its tool calls,
and so does one of the service's own lines, which names no provider.

A tool call whose input was not whole JSON goes back only in that plain way, as a
call with an empty input, and only when it got a result: OpenAI refuses a
conversation that holds a call without one, or a result without its call.

What was saved of the conversation is never changed by any of this.
"""

from collections.abc import Callable, Sequence, Set

from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage

_SAVED_KEY = "saved_key"


def noted(reply: AIMessage, saved_key: str) -> AIMessage:
    """The reply with the saved key that made it, named by a word that says nothing of the key."""
    metadata = {**reply.response_metadata, _SAVED_KEY: saved_key}
    return reply.model_copy(update={"response_metadata": metadata})


def written_by(reply: AIMessage, maker: str, saved_key: str | None = None) -> bool:
    """Whether ``maker``, as LangChain's package names it, wrote the reply, for ``saved_key``."""
    metadata = reply.response_metadata
    return metadata.get("model_provider") == maker and (
        saved_key is None or metadata.get(_SAVED_KEY) == saved_key
    )


def _emptied(reply: AIMessage, answered: Set[str]) -> list[ToolCall]:
    """The reply's calls that cannot be read and got a result, each with an empty input."""
    return [
        ToolCall(name=call["name"], args={}, id=call["id"])
        for call in reply.invalid_tool_calls
        if call["name"] is not None and call["id"] in answered
    ]


def prepared(
    messages: Sequence[BaseMessage], goes_back_whole: Callable[[AIMessage], bool]
) -> list[BaseMessage]:
    """The messages, each reply that does not go back whole as its words and tool calls alone."""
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
