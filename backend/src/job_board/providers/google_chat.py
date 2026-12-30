"""LangChain's Gemini as this service asks it, imported only where it is used.

It loads the client, which ``google`` must not (see ``provider``).
"""

from functools import partial
from typing import Any

import httpx2
from google.genai.errors import APIError
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError

from job_board.providers.failed_requests import naming_an_unreadable_reply

# Google's client raises a lost connection as it comes, so httpx2's is among them.
ERRORS = (APIError, ChatGoogleGenerativeAIError, httpx2.RequestError)


class SaysNothing(Exception):
    """An answer that came as a success and is no reply.

    Not one of ``ERRORS``, so that the block it is raised in makes it an ``UnreadableReply``.
    """


def _says_nothing(result: ChatResult) -> bool:
    """LangChain's package makes an empty message of any JSON it finds no reply in, and of an
    empty body. A reply reports its tokens or says how it ended, even one with no words,
    and a prompt that Google blocked says so.
    """
    (reply,) = result.generations
    message = reply.message
    assert isinstance(message, AIMessage)
    ended = (reply.generation_info or {}).get("finish_reason")
    blocked = message.response_metadata.get("prompt_feedback")
    called = message.tool_calls or message.invalid_tool_calls
    return not (message.text or called or message.usage_metadata or ended or blocked)


class NamesAnUnreadableReply(ChatGoogleGenerativeAI):
    # Google keeps a prompt that is long enough without being asked, and charges for it from
    # 2027-01-12: https://aistudio.google.com/docs/caching, read on 2026-12-25.
    keeps_what_it_reads: bool = True

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if not self.keeps_what_it_reads:
            kwargs["cache_control"] = {"mode": "off"}
        making = partial(self._prepare_request, messages, stop=stop, **kwargs)
        with naming_an_unreadable_reply(ERRORS, making):
            result = await super()._agenerate(messages, stop, run_manager, **kwargs)
            if _says_nothing(result):
                raise SaysNothing
            return result
