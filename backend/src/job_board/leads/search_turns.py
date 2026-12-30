"""A person's turns at searching their own leads."""

import asyncio
from weakref import WeakValueDictionary


class SearchTurns:
    """One search of a person's leads at a time; that person's others wait for it.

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
        """The person's turn, to be held for the whole search and by nothing longer."""
        return self._turns.setdefault(person_id, asyncio.Lock())
