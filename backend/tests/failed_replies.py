"""How a request to Anthropic goes wrong: its errors, and its replies that say too little."""

import anthropic
import httpx2
from langchain_core.messages import AIMessage


def status_error(
    status: int, said: str = "refused", code: str | None = None
) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request)
    kinds: dict[int, type[anthropic.APIStatusError]] = {
        401: anthropic.AuthenticationError,
        500: anthropic.InternalServerError,
    }
    details = {} if code is None else {"details": {"error_code": code}}
    kind = {401: "authentication_error", 402: "billing_error"}.get(status, "api_error")
    body = {"type": "error", "error": {"type": kind, "message": said, **details}}
    return kinds.get(status, anthropic.APIStatusError)(said, response=response, body=body)


def timed_out() -> anthropic.APITimeoutError:
    return anthropic.APITimeoutError(
        httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    )


def never_connected() -> anthropic.APITimeoutError:
    """The same error, raised as the client does when no connection was made in time."""
    error = timed_out()
    error.__cause__ = httpx2.ConnectTimeout("no connection")
    return error


def cut_off() -> AIMessage:
    return AIMessage("Saving your", response_metadata={"stop_reason": "max_tokens"})


def declined() -> AIMessage:
    return AIMessage("Saving your", response_metadata={"stop_reason": "refusal"})
