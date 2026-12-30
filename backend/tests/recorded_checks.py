"""A check of a model key through a transport that keeps each request and answers as a test says."""

from collections.abc import Callable, Coroutine

import anthropic
import httpx2
from with_anthropic import check_with_anthropic

from job_board.model_key.check import CheckOutcome
from job_board.providers.anthropic import MODEL as CHECK_MODEL

Handler = Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]


MODEL = {
    "type": "model",
    "id": CHECK_MODEL,
    "display_name": "Claude Opus 5.5",
    "created_at": "2026-10-01T00:00:00Z",
}


class Recorder:
    """Answers every request alike and keeps each one it was sent."""

    def __init__(self, answer: Callable[[], httpx2.Response]) -> None:
        self.answer = answer
        self.requests: list[httpx2.Request] = []

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.answer()


async def run_check(key: str, handler: Handler) -> CheckOutcome:
    transport = httpx2.MockTransport(handler)
    return await check_with_anthropic(
        key, http_client=anthropic.DefaultAsyncHttpxClient(transport=transport)
    )


FAILURES: dict[str, Exception] = {
    "a connection error": httpx2.ConnectError("connection refused"),
    "a timeout": httpx2.ReadTimeout("timed out"),
}
