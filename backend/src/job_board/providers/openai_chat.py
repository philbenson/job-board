"""LangChain's OpenAI as this service asks it, imported only where it is used.

It loads the client, which ``openai`` must not (see ``provider``).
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
from job_board.providers.provider import ReplyFailed


class NamesItsFailures(ChatOpenAI):
    """Raises ``ReplyFailed`` for a reply that failed, and ``UnreadableReply`` for one that
    cannot be read.

    For the first, LangChain raises a ``ValueError`` with OpenAI's whole error, which no
    caller could tell from a fault of its own, and whose message may quote the request.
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
