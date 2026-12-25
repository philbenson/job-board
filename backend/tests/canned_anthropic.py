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
    """A reply that ends for ``stop_reason``, its text block ``text``, none when None.

    Thinking is always on for this model and its text is asked to be left out,
    so every reply opens with a thinking block holding only its signature.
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


# What Anthropic says, with a 400, of a prepaid balance that is empty and of a limit the
# person set, on their whole account or on the one workspace the key belongs to. Its page
# on rate limits gives the words of the two limits (read on 2026-12-25), and no page gives
# those of an empty balance.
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
# What it says, with a 429 of the type every rate limit has, of the most the account's usage tier
# may spend in a month, and the code it documents for telling the two apart (the same page).
TIER_CAP = (
    "You have reached your API usage limits: your organization has crossed its monthly API usage "
    "threshold, set based on your organization's API tier. "
    "You will regain access on 2026-10-01 at 00:00 UTC."
)
TIER_CAP_CODE = "enforced_spend_limit_reached"


def error(
    status: int, kind: str, said: object = "refused in a test", code: str | None = None
) -> Reply:
    """An error reply whose message is ``said``, or that holds no message when None.

    ``code`` is the one its details give, and without it there are no details.
    """
    body: dict[str, object] = {"type": kind}
    if said is not None:
        body["message"] = said
    if code is not None:
        body["details"] = {"error_code": code}
    return Reply(status, {"type": "error", "error": body})
