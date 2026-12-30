"""What a model sent in the form it was asked for, or the reason there is nothing to read."""

import json
from typing import Any

from langchain_core.exceptions import ModelRefusalError
from langchain_core.messages import AIMessage

from job_board.model_runs.run_errors import EmptyReply, ModelDeclined, ReplyCutOff
from job_board.providers.provider import Provider
from job_board.text.written_by_models import keepable


def sent_in(provider: Provider, answer: dict[str, Any]) -> Any:
    """What the reply's JSON says, whatever its shape, or the reason there is none, raised.

    Read from the reply's own text, whole: the client's parser mends JSON that ended
    early, and would give half an answer for a whole one. What is raised never quotes it.
    """
    reply: AIMessage = answer["raw"]
    ending = provider.ending(reply)
    if ending == "declined" or isinstance(answer["parsing_error"], ModelRefusalError):
        raise ModelDeclined
    if ending == "cut-off":
        raise ReplyCutOff
    try:
        # By Python's own reader: pydantic's refuses a whole reply for half a surrogate pair.
        return json.loads(reply.text)
    except ValueError:
        raise EmptyReply from None


def line_in(text: object, *, longest: int) -> str | None:
    """The text as one line that can be kept and shown, or None when it is not one."""
    if not isinstance(text, str):
        return None
    line = " ".join(keepable(text).split())
    return line if line and len(line) <= longest else None
