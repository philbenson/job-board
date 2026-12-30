"""LangChain's Claude as this service asks it, imported only where it is used.

It loads the client, which ``anthropic`` must not (see ``provider``).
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
    """Connects within ``CONNECT_SECONDS``, follows no redirect, and raises
    ``UnreadableReply`` for a reply that cannot be read.

    LangChain takes the timeout as one number, which the client applies to connecting as
    much as to reading. Each client here is LangChain's own, copied with the two set
    apart, so it keeps LangChain's shared connections.
    """

    def _adjusted[Client: (anthropic.Client, anthropic.AsyncClient)](
        self, client: Client
    ) -> Client:
        """The redirects are turned off in the shared connections themselves, which LangChain
        takes no setting for and the client keeps under a private name. Should an upgrade
        change that, ``test_nothing_is_taken_along_by_a_redirect`` in
        tests/providers/test_every_provider.py fails.
        """
        client._client.follow_redirects = False  # noqa: SLF001 (no public name)
        timeout = anthropic.Timeout(self.default_request_timeout, connect=CONNECT_SECONDS)
        return client.with_options(timeout=timeout)

    @cached_property
    def _client(self) -> anthropic.Client:
        return self._adjusted(super()._client)

    @cached_property
    def _async_client(self) -> anthropic.AsyncClient:
        return self._adjusted(super()._async_client)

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
