"""What Anthropic asks for a million tokens of each kind, for each model used on a person's key.

A cost is worked out when it is asked for, never stored, so every day counted is
priced as on PRICES_READ_ON: after a price changes, the days before the change
are off by the difference. Prices are the published ones for a request that may
run anywhere, so what is particular to a person's own account is in none of them:
a discount, a tax, and the tenth more that Anthropic asks for every token of a
workspace that keeps its requests in the United States.

``frontend/src/components/keyCosts.ts`` has the same prices for what a key is
likely to cost, and its test fails while the two differ.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

A_MILLION = 1_000_000


@dataclass(frozen=True)
class Price:
    """US dollars for a million tokens of each kind the counts keep apart."""

    input: Decimal  # neither read from the cache nor written to it
    cache_read: Decimal
    # For keeping them five minutes, the lifetime both prompts ask for. An hour costs more.
    cache_write: Decimal
    output: Decimal  # what the model thinks is billed as what it writes


# https://platform.claude.com/docs/en/about-claude/pricing, read on the day below.
PRICES_READ_ON = date(2026, 12, 24)
# By the name the code asks for. A model that is no longer asked for stays while
# the answers still reach back to a day it was used on.
PRICES: Mapping[str, Price] = {
    "claude-opus-5-5": Price(
        input=Decimal("4"),
        cache_read=Decimal("0.20"),
        cache_write=Decimal("5"),
        output=Decimal("20"),
    ),
}


def cost_in_cents(
    model: str, *, plain: int, cache_read: int, cache_write: int, output: int
) -> Decimal | None:
    """What the tokens of each kind cost, unrounded, or None for a model with no price here."""
    price = PRICES.get(model)
    if price is None:
        return None
    dollars = (
        plain * price.input
        + cache_read * price.cache_read
        + cache_write * price.cache_write
        + output * price.output
    ) / A_MILLION
    return dollars * 100
