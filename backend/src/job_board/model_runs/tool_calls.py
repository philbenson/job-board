"""What every set of a model's tools needs: input schemas a model is sent, and refusals.

Invariant: a refusal quotes nothing of the input it refuses but the names of its fields.
"""

from typing import Any

from langchain_core.messages import AIMessage, ToolCall, ToolMessage
from pydantic import BaseModel, ValidationError

from job_board.text.length_limits import LONGEST_TAKEN, MOST_TAKEN

NO_SUCH_TOOL = "No tool has that name; the tools are the ones listed."


def input_schema(body: type[BaseModel]) -> dict[str, Any]:
    """The schema with each ``$ref`` replaced by the definition it names, and without what
    ``job_board.text.length_limits`` adds for this service alone.

    A body that refers to itself would never end here.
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
    # The model's client gives every call an id, though LangChain's type allows none.
    return call["id"] or ""


def refused(call: ToolCall, why: str) -> ToolMessage:
    return ToolMessage(why, tool_call_id=call_id(call), name=call["name"], status="error")


def unread_calls(reply: AIMessage, why: str) -> list[ToolMessage]:
    """A refusal of each of the reply's calls whose input was not whole.

    ``job_board.providers.history`` shows such a call as one with an empty input. It is
    never run as one, since a tool may take an empty input and do what nobody asked for.
    """
    return [
        refused(ToolCall(name=call["name"], args={}, id=call["id"]), why)
        for call in reply.invalid_tool_calls
        if call["name"] is not None and call["id"] is not None
    ]


def problems(refusal: ValidationError) -> str:
    named = (
        f"{'.'.join(str(step) for step in problem['loc']) or 'the input'}: {problem['type']}"
        for problem in refusal.errors(include_url=False, include_input=False, include_context=False)
    )
    return "; ".join(named)
