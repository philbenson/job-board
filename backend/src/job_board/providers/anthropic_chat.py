"""LangChain's Claude as this service asks it: apart from ``anthropic``, to be imported when used.

A class made from a client's own needs the client to be imported with it.
``anthropic`` is imported wherever the service names its providers, so it
imports this module only inside the functions that need it.
"""

from functools import cached_property, partial
from typing import Any

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult

from job_board.providers.failed_requests import naming_an_unreadable_reply
from job_board.providers.provider import CONNECT_SECONDS


class ConnectsSoon(ChatAnthropic):
    """LangChain's Claude, its requests connecting within ``CONNECT_SECONDS``.

    A reply that cannot be read is raised as ``UnreadableReply``.

    LangChain takes the timeout as one number, which the client applies to
    connecting as much as to reading. Each client here is LangChain's own,
    copied with the two set apart, so it keeps LangChain's shared connections.
    """

    @property
    def _request_timeout(self) -> anthropic.Timeout:
        return anthropic.Timeout(self.default_request_timeout, connect=CONNECT_SECONDS)

    @cached_property
    def _client(self) -> anthropic.Client:
        return super()._client.with_options(timeout=self._request_timeout)

    @cached_property
    def _async_client(self) -> anthropic.AsyncClient:
        return super()._async_client.with_options(timeout=self._request_timeout)

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        making = partial(self._get_request_payload, messages, stop=stop, **kwargs)
        with naming_an_unreadable_reply((anthropic.APIError,), making):
            return await super()._agenerate(messages, stop, run_manager, **kwargs)
