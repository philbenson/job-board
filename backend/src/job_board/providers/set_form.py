"""Reading a reply that was asked for in a set form, for the providers whose package raises instead.

A reply that was cut off or declined was paid for too, so it has to be counted, and who
asked has to be told which of the two it was.
"""

from collections.abc import Callable
from typing import Any

from langchain_core.exceptions import ModelRefusalError, OutputParserException
from langchain_core.messages import AIMessage
from langchain_core.output_parsers import (
    BaseCumulativeTransformOutputParser,
    JsonOutputParser,
    PydanticOutputParser,
)
from langchain_core.outputs import ChatGeneration
from langchain_core.runnables import RunnableLambda

from job_board.providers.provider import AnswerForm, Ending


def reading(
    form: AnswerForm, ending: Callable[[AIMessage], Ending]
) -> RunnableLambda[AIMessage, dict[str, Any]]:
    """Raises nothing that the reply caused: ``parsing_error`` holds it.

    ``parsed`` can be half an answer with no error, since the parser mends JSON that ended
    early: ask ``ending`` first.
    """
    parser: BaseCumulativeTransformOutputParser[Any] = (
        JsonOutputParser() if isinstance(form, dict) else PydanticOutputParser(pydantic_object=form)
    )

    def read(reply: AIMessage) -> dict[str, Any]:
        if ending(reply) == "declined":
            return {"raw": reply, "parsed": None, "parsing_error": ModelRefusalError()}
        try:
            parsed = parser.parse_result([ChatGeneration(message=reply)])
            return {"raw": reply, "parsed": parsed, "parsing_error": None}
        except OutputParserException as error:
            return {"raw": reply, "parsed": None, "parsing_error": error}

    return RunnableLambda(read)
