"""LangChain's Claude as this service asks it: apart from ``anthropic``, to be imported when used.

A class made from a client's own needs the client to be imported with it.
``anthropic`` is imported wherever the service names its providers, so it
reaches for this module only when a chat model is first built.
"""

from functools import cached_property

import anthropic
from langchain_anthropic import ChatAnthropic

# A host that cannot be reached fails the run in seconds rather than after the
# whole reply's timeout; one that can connects in well under a second.
CONNECT_SECONDS = 5.0


class ConnectsSoon(ChatAnthropic):
    """LangChain's Claude, its requests connecting within ``CONNECT_SECONDS``.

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
