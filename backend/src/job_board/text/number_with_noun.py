"""A number with what it counts, for a sentence that a person or a model reads."""


def with_noun(count: int, noun: str) -> str:
    """``1 message``, and ``2 messages``: only for a noun that an ``s`` makes plural."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
