"""Canned answers of Anthropic's Messages API, for a local server to give."""

import json
from typing import Any

from canned_server import CannedServer as CannedAnthropic
from canned_server import Reply
from canned_server import canned_server as canned_anthropic

from job_board.providers.anthropic import MODEL as CHECK_MODEL

__all__ = ["CannedAnthropic", "Reply", "canned_anthropic"]

SIGNATURE = "c2lnbmVk"


def message(text: str | None, *, stop_reason: str = "end_turn") -> Reply:
    """A reply with one text block, or none when ``text`` is None.

    It opens with a thinking block that holds only a signature: this model always thinks, and is
    asked to leave the thoughts out.
    """
    thinking = {"type": "thinking", "thinking": "", "signature": SIGNATURE}
    content = [thinking] if text is None else [thinking, {"type": "text", "text": text}]
    return Reply(
        200,
        {
            "id": "msg_canned",
            "type": "message",
            "role": "assistant",
            "model": CHECK_MODEL,
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
    )


def rating(score: int, reason: str, **details: Any) -> Reply:
    return message(json.dumps({"score": score, "reason": reason, **details}))


# What Anthropic says, with a 400, of an empty prepaid balance and of a limit the person set, on
# their account or on the key's workspace. Its page on rate limits gives the words of the two limits
# (read on 2026-12-25); no page gives those of an empty balance.
EMPTY_BALANCE = (
    "Your credit balance is too low to access the Anthropic API. "
    "Please go to Plans & Billing to upgrade or purchase credits."
)
OWN_LIMIT = (
    "You have reached your specified API usage limits. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
WORKSPACE_LIMIT = (
    "You have reached your specified workspace API usage limits. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
# What it says, with a 429 like any rate limit's, when the account's usage tier has spent its most
# for the month, and the code it documents for telling the two apart (the same page).
TIER_CAP = (
    "You have reached your API usage limits: your organization has crossed its monthly API usage "
    "threshold, set based on your organization's API tier. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
TIER_CAP_CODE = "enforced_spend_limit_reached"


def error(
    status: int, kind: str, said: object = "refused in a test", code: str | None = None
) -> Reply:
    """An error reply. With ``said`` None it holds no message, and without ``code`` no details."""
    body: dict[str, object] = {"type": kind}
    if said is not None:
        body["message"] = said
    if code is not None:
        body["details"] = {"error_code": code}
    return Reply(status, {"type": "error", "error": body})
