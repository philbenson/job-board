"""What every provider's failed requests share: how the two silences are told apart, and a refusal.

A reason is written to a table, a log and an answer, and an error's message may
quote the request. So a reason is made here of a status and of codes that look
like codes, and never of a message.
"""

import re

import httpx2

# Named only when it looks like one.
_CODE = re.compile(r"[a-z0-9_]{1,64}")


def never_connected(error: BaseException) -> bool:
    """Whether the request ran out of time before it had a connection to go out on.

    The clients report that and a slow reply as one kind of error, and LangChain
    wraps it in its own: only the error at the bottom tells the two apart.
    """
    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, httpx2.ConnectTimeout):
        cause = cause.__cause__
    return cause is not None


def refused(status: int, *codes: object) -> str:
    named = [code for code in codes if isinstance(code, str) and _CODE.fullmatch(code)]
    return f"refused-{status}" + (f" ({', '.join(named)})" if named else "")
