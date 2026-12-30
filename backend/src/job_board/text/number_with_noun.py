def with_noun(count: int, noun: str) -> str:
    """Only for a noun that an ``s`` makes plural."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
