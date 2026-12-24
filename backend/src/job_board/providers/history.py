"""The conversation so far, made ready to send to a provider that did not write all of it.

A person can save another key while an interview waits for an answer, of the same
provider or of another. A reply holds more than its words and its tool calls:
what the model thought, signed or sealed, and ids, which only the one that made
it can read. OpenAI and Google may refuse them from another key, and would then
refuse the same conversation at every attempt after it.

So a reply goes back whole only to the provider, and where that matters to the
saved key, that made it. To any other it goes as its words and its tool calls,
and so does one of the service's own lines, which names no provider.

A tool call whose input was not whole JSON got no result, and OpenAI refuses a
conversation that holds a call without one. So a reply with such a call goes in
the same plain way, which leaves the call out.

What was saved of the conversation is never changed by any of this.
"""

from collections.abc import Callable, Sequence

from langchain_core.messages import AIMessage, BaseMessage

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


def prepared(
    messages: Sequence[BaseMessage], goes_back_whole: Callable[[AIMessage], bool]
) -> list[BaseMessage]:
    """The messages, each reply that does not go back whole as its words and tool calls alone."""
    return [
        AIMessage(message.text, tool_calls=message.tool_calls)
        if isinstance(message, AIMessage)
        and (message.invalid_tool_calls or not goes_back_whole(message))
        else message
        for message in messages
    ]
