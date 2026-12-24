"""Each provider with its own way of saying the same things, for the tests that hold for all."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import canned_anthropic
import canned_google
import canned_openai
import canned_tool_use
from canned_server import Reply
from usage_rows import KINDS, reporting

from job_board.providers import anthropic, anthropic_chat, google, openai
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.google import GOOGLE
from job_board.providers.openai import OPENAI
from job_board.providers.provider import Provider


@dataclass(frozen=True)
class Canned:
    """A provider, and how its API says each thing."""

    provider: Provider
    address: tuple[ModuleType, str]  # the module that names its address, and what as
    connects_in: ModuleType  # the module that sets how long connecting may take
    said: Callable[[str], Reply]
    kinds: tuple[int, int, int, int]  # the counts ``said`` reports, as the meter keeps them
    cut_off: Callable[[str], Reply]
    declined: Callable[[], Reply]
    calling: Callable[[str, dict[str, Any]], Reply]
    error: Callable[[int, str], Reply]  # of a status, with a message


ANTHROPICS = Canned(
    ANTHROPIC,
    address=(anthropic, "ANTHROPIC_API"),
    connects_in=anthropic_chat,
    said=lambda text: reporting(canned_anthropic.message(text)),
    kinds=KINDS,
    cut_off=lambda text: canned_anthropic.message(text, stop_reason="max_tokens"),
    declined=lambda: canned_anthropic.message(None, stop_reason="refusal"),
    calling=canned_tool_use.tool_use,
    error=lambda status, said: canned_anthropic.error(status, "api_error", said),
)
OPENAIS = Canned(
    OPENAI,
    address=(openai, "OPENAI_API"),
    connects_in=openai,
    said=canned_openai.said,
    kinds=KINDS,
    cut_off=canned_openai.cut_off,
    declined=canned_openai.declined,
    calling=lambda name, arguments: canned_openai.calling(name, json.dumps(arguments)),
    error=lambda status, said: canned_openai.error(status, "an_invented_code", said=said),
)
GOOGLES = Canned(
    GOOGLE,
    address=(google, "GOOGLE_API"),
    connects_in=google,
    said=canned_google.said,
    kinds=(7, 1100, 0, 41),  # it reports no tokens written to its cache
    cut_off=canned_google.cut_off,
    # Stopped with all of it written, for a reason LangChain does not take for declining.
    declined=lambda: canned_google.said('{"score": 4, "reason": "A close match."}', "RECITATION"),
    calling=canned_google.calling,
    error=lambda status, said: canned_google.error(status, "AN_INVENTED_STATUS", said=said),
)
# Those that give each chat model connections of its own.
CLOSED_BY_WHOEVER_BUILT = [OPENAIS, GOOGLES]
EVERY = [ANTHROPICS, *CLOSED_BY_WHOEVER_BUILT]
