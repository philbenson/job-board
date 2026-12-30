"""What every set of a model's tools needs: input schemas a model is sent, and refusals.

Invariant: a refusal quotes nothing of the input it refuses but the names of its
fields: each problem is said by its place in the input and its kind.
"""

from typing import Any

from langchain_core.messages import AIMessage, ToolCall, ToolMessage
from pydantic import BaseModel, ValidationError

from job_board.text.length_limits import LONGEST_TAKEN, MOST_TAKEN

NO_SUCH_TOOL = "No tool has that name; the tools are the ones listed."


def input_schema(body: type[BaseModel]) -> dict[str, Any]:
    """The model's schema with each ``$ref`` replaced by the definition it names, and no ``$defs``.

    It is without the names of this service's own that ``job_board.text.length_limits`` adds,
    which mean nothing to a provider. For models that never refer to themselves, so the
    replacing ends.
    """
    schema = body.model_json_schema()
    definitions: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                named = definitions[node["$ref"].removeprefix("#/$defs/")]
                beside = {key: resolve(value) for key, value in node.items() if key != "$ref"}
                return {**resolve(named), **beside}
            return {
                key: resolve(value)
                for key, value in node.items()
                if key != "$defs" and key not in (LONGEST_TAKEN, MOST_TAKEN)
            }
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    resolved: dict[str, Any] = resolve(schema)
    return resolved


def call_id(call: ToolCall) -> str:
    # The model's client names every call; LangChain's type allows a call without one.
    return call["id"] or ""


def refused(call: ToolCall, why: str) -> ToolMessage:
    return ToolMessage(why, tool_call_id=call_id(call), name=call["name"], status="error")


def unread_calls(reply: AIMessage, why: str) -> list[ToolMessage]:
    """A refusal, saying why, of each of the reply's calls whose input was not whole.

    ``job_board.providers.history`` shows such a call as one with an empty input. It is
    never run as one, since a tool may take an empty input and do what nobody asked for.
    """
    return [
        refused(ToolCall(name=call["name"], args={}, id=call["id"]), why)
        for call in reply.invalid_tool_calls
        if call["name"] is not None and call["id"] is not None
    ]


def problems(refusal: ValidationError) -> str:
    """Each problem by its place in the input and its kind, quoting no value of the input."""
    named = (
        f"{'.'.join(str(step) for step in problem['loc']) or 'the input'}: {problem['type']}"
        for problem in refusal.errors(include_url=False, include_input=False, include_context=False)
    )
    return "; ".join(named)
