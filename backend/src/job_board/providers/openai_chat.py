"""LangChain's OpenAI as this service asks it: apart from ``openai``, to be imported when used.

A class made from a client's own needs the client to be imported with it.
``openai`` is imported wherever the service names its providers, so it imports
this module only inside the functions that need it.
"""

from functools import partial
from typing import Any

import openai
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI
from openai.types.responses import ResponseError

from job_board.providers.failed_requests import naming_an_unreadable_reply


class ReplyFailed(Exception):
    """A request answered as a success, with a reply that says it failed. Holds the code alone."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NamesItsFailures(ChatOpenAI):
    """LangChain's OpenAI, a reply that failed raised as ``ReplyFailed``, and one that
    cannot be read as ``UnreadableReply``.

    LangChain raises a ``ValueError`` with OpenAI's whole error for it, which no
    caller could tell from a fault of its own, and whose message may quote the
    request.
    """

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        making = partial(self._get_request_payload, messages, stop=stop, **kwargs)
        with naming_an_unreadable_reply((openai.APIError, ReplyFailed), making):
            try:
                return await super()._agenerate(messages, stop, run_manager, **kwargs)
            except ValueError as error:
                said = error.args[0] if error.args else None
                if not isinstance(said, ResponseError):
                    raise
                raise ReplyFailed(said.code) from None
