"""Canned answers of Google's Gemini API, for a local server to give."""

from typing import Any

from canned_server import Reply

from job_board.providers.google import MODEL

CALL_ID = "call_canned"
# What the model thought, as Google hands it over to be brought back, and to nobody to read.
SIGNATURE = "c2lnbmVkIGJ5IEdvb2dsZQ=="
# Counts that all differ, so none can stand in another's place unseen. Google puts what
# was read from its cache inside the prompt, what was thought beside the reply, and says
# nothing of what it wrote to its cache.
REPORTED = {
    "promptTokenCount": 1107,
    "cachedContentTokenCount": 1100,
    "candidatesTokenCount": 11,
    "thoughtsTokenCount": 30,
    "totalTokenCount": 1148,
}


def response(*parts: dict[str, Any], finish: str = "STOP", **changes: Any) -> Reply:
    """A reply holding ``parts``, that ended for ``finish``."""
    candidate = {"content": {"role": "model", "parts": [*parts]}, "finishReason": finish}
    return Reply(
        200,
        {
            "candidates": [{**candidate, "index": 0}],
            "usageMetadata": REPORTED,
            "modelVersion": MODEL,
            "responseId": "response_canned",
            **changes,
        },
    )


def said(text: str, finish: str = "STOP") -> Reply:
    return response({"text": text, "thoughtSignature": SIGNATURE}, finish=finish)


def cut_off(text: str) -> Reply:
    """A reply that reached the token limit, with what it had written by then."""
    return said(text, "MAX_TOKENS") if text else response(finish="MAX_TOKENS")


def ended(finish: str) -> Reply:
    """A reply that came to nothing, for ``finish``: no content at all."""
    reply = response()
    reply.body["candidates"] = [{"finishReason": finish, "index": 0}]
    return reply


def blocked() -> Reply:
    """An answer to a prompt that Google blocked: no reply, and why."""
    reply = response(promptFeedback={"blockReason": "PROHIBITED_CONTENT"})
    del reply.body["candidates"]
    return reply


def calling(name: str, arguments: dict[str, Any]) -> Reply:
    call = {"id": CALL_ID, "name": name, "args": arguments}
    return response({"functionCall": call, "thoughtSignature": SIGNATURE})


def error(status: int, named: str, *reasons: str, said: str = "refused in a test") -> Reply:
    """An error of the status Google names, with each reason in a detail of its own."""
    details = [
        {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}
        for reason in reasons
    ]
    body = {"code": status, "message": said, "status": named, "details": details}
    return Reply(status, {"error": body})
