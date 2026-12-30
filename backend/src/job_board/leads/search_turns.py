"""One search of a person's leads at a time."""

import asyncio
from weakref import WeakValueDictionary


class SearchTurns:
    """A person's searches of their leads wait for each other.

    A search reads every lead of theirs in a thread, which shares the interpreter
    with every other request, while it keeps one of the database connections that
    everybody shares. Twenty at once would leave none for anyone else.

    None is refused. The pages send a new search over one still under way, and the
    service goes on with the first, so ordinary use has a few of them waiting.
    """

    def __init__(self) -> None:
        # Weak, so that nothing is kept of a person who has no search under way.
        self._turns: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()

    def of(self, person_id: int) -> asyncio.Lock:
        """The person's turn. The caller holds it for the whole search and no longer."""
        return self._turns.setdefault(person_id, asyncio.Lock())
