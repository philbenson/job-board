"""Canned answers of OpenAI's Responses API, for a local server to give."""

from itertools import count
from typing import Any

from canned_server import Reply

from job_board.providers.openai import MODEL

CALL_ID = "call_canned"
# Each reply has a name of its own, as OpenAI's do: a conversation that is kept takes
# two of one name for one.
_NUMBERS = count(1)
# What the model thought, as OpenAI hands it over to be brought back, and to nobody to read.
SEALED = "sealed by OpenAI"
# Four counts that all differ, so none can stand in another's place unseen.
REPORTED = {
    "input_tokens": 1337,
    "input_tokens_details": {"cached_tokens": 1100, "cache_write_tokens": 230},
    "output_tokens": 41,
    "output_tokens_details": {"reasoning_tokens": 30},
    "total_tokens": 1378,
}


def reasoning(number: int = 1) -> dict[str, Any]:
    return {
        "id": f"rs_canned_{number}",
        "type": "reasoning",
        "summary": [],
        "encrypted_content": SEALED,
    }


def response(*output: dict[str, Any], **changes: Any) -> Reply:
    """A reply holding ``output``, after the reasoning every reply of this model opens with."""
    return Reply(
        200,
        {
            "id": f"resp_canned_{next(_NUMBERS)}",
            "object": "response",
            "created_at": 1798000000,
            "status": "completed",
            "error": None,
            "incomplete_details": None,
            "instructions": None,
            "metadata": {},
            "model": MODEL,
            "output": [reasoning(), *output],
            "parallel_tool_calls": True,
            "temperature": 1.0,
            "tool_choice": "auto",
            "tools": [],
            "top_p": 1.0,
            "store": False,
            "usage": REPORTED,
            **changes,
        },
    )


def _message(*content: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "msg_canned",
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": list(content),
    }


def said(text: str) -> Reply:
    return response(_message({"type": "output_text", "text": text, "annotations": []}))


def cut_off(text: str) -> Reply:
    """A reply that reached the token limit, with what it had written by then."""
    reply = said(text)
    reply.body.update(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
    return reply


def filtered(text: str) -> Reply:
    """A reply that OpenAI's content filter ended."""
    reply = said(text)
    reply.body.update(status="incomplete", incomplete_details={"reason": "content_filter"})
    return reply


def declined() -> Reply:
    return response(_message({"type": "refusal", "refusal": "I can't help with that."}))


def calling(name: str, arguments: str) -> Reply:
    """A reply calling the tool ``name`` with ``arguments``, which are JSON in a text."""
    return response(
        {
            "id": "fc_canned",
            "type": "function_call",
            "call_id": CALL_ID,
            "name": name,
            "arguments": arguments,
            "status": "completed",
        }
    )


def failed(code: str, message: str) -> Reply:
    """An answer of 200 whose reply says that it failed."""
    return response(status="failed", error={"code": code, "message": message}, output=[])


def error(
    status: int, code: str | None, kind: str | None = None, said: str = "refused in a test"
) -> Reply:
    body = {"message": said, "type": kind, "param": None, "code": code}
    return Reply(status, {"error": body})
