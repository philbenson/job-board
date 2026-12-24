"""Each provider with its own way of saying the same things, for the tests that hold for all."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import canned_anthropic
import canned_openai
import canned_tool_use
from canned_server import Reply
from usage_rows import reporting

from job_board.providers import anthropic_chat, openai
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.openai import OPENAI
from job_board.providers.provider import Provider


@dataclass(frozen=True)
class Canned:
    """A provider, and how its API says each thing."""

    provider: Provider
    connects_in: ModuleType  # the module that sets how long connecting may take
    said: Callable[[str], Reply]  # reporting the four counts of ``KINDS``
    cut_off: Callable[[str], Reply]
    declined: Callable[[], Reply]
    calling: Callable[[str, dict[str, Any]], Reply]
    error: Callable[[int, str], Reply]  # of a status, with a message


ANTHROPICS = Canned(
    ANTHROPIC,
    connects_in=anthropic_chat,
    said=lambda text: reporting(canned_anthropic.message(text)),
    cut_off=lambda text: canned_anthropic.message(text, stop_reason="max_tokens"),
    declined=lambda: canned_anthropic.message(None, stop_reason="refusal"),
    calling=canned_tool_use.tool_use,
    error=lambda status, said: canned_anthropic.error(status, "api_error", said),
)
OPENAIS = Canned(
    OPENAI,
    connects_in=openai,
    said=canned_openai.said,
    cut_off=canned_openai.cut_off,
    declined=canned_openai.declined,
    calling=lambda name, arguments: canned_openai.calling(name, json.dumps(arguments)),
    error=lambda status, said: canned_openai.error(status, "an_invented_code", said=said),
)
# Those that give each chat model connections of its own.
CLOSED_BY_WHOEVER_BUILT = [OPENAIS]
EVERY = [ANTHROPICS, *CLOSED_BY_WHOEVER_BUILT]
