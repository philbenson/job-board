"""Models that answer a batch as a test says, the errors they raise, and one person's batch."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import anthropic
import httpx2
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models import LanguageModelInput
from langchain_core.runnables import RunnableLambda
from planted_batches import SERVICE_KEY
from scripted_model import Openings
from sqlalchemy.ext.asyncio import AsyncEngine
from with_anthropic import anthropic_model

from job_board.database import make_sessionmaker
from job_board.scoring.batch import BatchResult, score_person
from job_board.scoring.model import ModelFactory, Rating, RatingModel

GOOD = Rating(score=4, reason="A close match.")
UNREADABLE = OutputParserException("Failed to parse Rating from completion")


class Fake:
    """A model factory whose models answer from ``replies`` in turn, the last one again.

    ``meanwhile`` happens each time with a request out, before its reply comes.
    """

    def __init__(self, *replies: object, meanwhile: Callable[[], None] = lambda: None) -> None:
        self.replies = list(replies)
        self.meanwhile = meanwhile
        self.keys: list[str] = []
        self.calls = 0
        self.openings = Openings()

    def __call__(self, key: str) -> AbstractAsyncContextManager[RatingModel]:
        self.keys.append(key)

        async def answer(messages: LanguageModelInput) -> object:
            self.calls += 1
            self.meanwhile()
            reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
            if isinstance(reply, BaseException):
                raise reply
            return reply

        return self.openings.of(RunnableLambda(answer))


class ByCompany(Fake):
    """A model factory whose answer is the company's own, or a good rating of any other's."""

    def __init__(self, **replies: Exception) -> None:
        super().__init__(GOOD)
        self.of_companies = replies

    def __call__(self, key: str) -> AbstractAsyncContextManager[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            self.calls += 1
            for company, reply in self.of_companies.items():
                if company in str(messages):
                    raise reply
            return GOOD

        return self.openings.of(RunnableLambda(answer))


def status_error(status: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request)
    kinds: dict[int, type[anthropic.APIStatusError]] = {
        401: anthropic.AuthenticationError,
        403: anthropic.PermissionDeniedError,
        404: anthropic.NotFoundError,
        429: anthropic.RateLimitError,
        500: anthropic.InternalServerError,
        529: anthropic.InternalServerError,
    }
    said = {
        401: "authentication_error",
        402: "billing_error",
        403: "permission_error",
    }.get(status)
    body = said and {"type": "error", "error": {"type": said, "message": "refused"}}
    return kinds.get(status, anthropic.APIStatusError)("refused", response=response, body=body)


def blocked_error(status: int) -> anthropic.APIStatusError:
    """A refusal that is not in Anthropic's own words, as of whatever stands before its API."""
    refusal = status_error(status)
    return type(refusal)("refused", response=refusal.response, body="<p>Blocked</p>")


def connection_error(kind: type[anthropic.APIConnectionError]) -> anthropic.APIConnectionError:
    return kind(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))


async def run(engine: AsyncEngine, person: int, factory: ModelFactory) -> BatchResult:
    return await score_person(
        engine, make_sessionmaker(engine), person, service_key=SERVICE_KEY, model_factory=factory
    )


def real(url: str, timeout: float = 5.0) -> ModelFactory:
    return lambda key: anthropic_model(key, base_url=url, timeout_seconds=timeout)
