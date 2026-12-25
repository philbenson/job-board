"""LangChain's Gemini as this service asks it: apart from ``google``, to be imported when used.

A class made from a client's own needs the client to be imported with it.
``google`` is imported wherever the service names its providers, so it imports
this module only inside the functions that need it.
"""

from functools import partial
from typing import Any

import httpx2
from google.genai.errors import APIError
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError

from job_board.providers.failed_requests import naming_an_unreadable_reply

# Google's client raises a lost connection as it comes, so httpx2's is among them.
ERRORS = (APIError, ChatGoogleGenerativeAIError, httpx2.RequestError)


class NamesAnUnreadableReply(ChatGoogleGenerativeAI):
    """LangChain's Gemini, a reply that cannot be read raised as ``UnreadableReply``."""

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        making = partial(self._prepare_request, messages, stop=stop, **kwargs)
        with naming_an_unreadable_reply(ERRORS, making):
            return await super()._agenerate(messages, stop, run_manager, **kwargs)
