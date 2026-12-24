"""The graph that rates one posting: one node, compiled once.

The model, built per batch on that person's key, and the provider it is of reach
the node through the run's context rather than its state, so neither is part of
what the graph reads, returns or could keep.
"""

import asyncio
from dataclasses import dataclass
from typing import Literal, TypedDict

from langchain_core.exceptions import ModelRefusalError, OutputParserException
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from job_board.providers.provider import Provider
from job_board.scoring.model import Rating, RatingModel, ReplyCutOff, reply_seconds
from job_board.scoring.prompt import prompt_messages

# Why a reply gave no rating: it could not be read as one, or it was cut off at
# the token limit, which says the limit is wrong rather than the reply.
type NoRating = Literal["unreadable", "cut-off"]


@dataclass(frozen=True)
class Context:
    provider: Provider
    model: RatingModel


class State(TypedDict, total=False):
    profile: str
    text: str
    rating: Rating | NoRating


async def _rate(state: State, runtime: Runtime[Context]) -> State:
    """Ask the model; a reply that is no valid rating is no rating.

    Such a reply is not retried: the same prompt would likely get the same
    answer, and each try costs the person. The parser's exception quotes the
    reply, so it is dropped here, never logged. A failed request raises.
    """
    messages = prompt_messages(runtime.context.provider, state["profile"], state["text"])
    try:
        reply = await runtime.context.model.ainvoke(messages)
    except ReplyCutOff:
        return {"rating": "cut-off"}
    except OutputParserException, ModelRefusalError:
        return {"rating": "unreadable"}
    return {"rating": reply if isinstance(reply, Rating) else "unreadable"}


def _build() -> CompiledStateGraph[State, Context, State, State]:
    builder = StateGraph(State, context_schema=Context)
    builder.add_node("rate", _rate)
    builder.add_edge(START, "rate")
    builder.add_edge("rate", END)
    return builder.compile()


RATING_GRAPH = _build()


async def rate(
    provider: Provider, model: RatingModel, profile: str, text: str
) -> Rating | NoRating:
    """The model's rating of one posting's ``text`` against the rendered ``profile``, or why not.

    Raises ``TimeoutError`` once the whole request has taken ``reply_seconds``. The
    client's own limit holds for each wait, so many short ones could pass it, and
    a batch that starts a rating counts on its ending in that time.
    """
    async with asyncio.timeout(reply_seconds(provider)):
        result = await RATING_GRAPH.ainvoke(
            {"profile": profile, "text": text}, context=Context(provider, model)
        )
    rating: Rating | NoRating = result["rating"]
    return rating
