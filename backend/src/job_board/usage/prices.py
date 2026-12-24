"""What a person's use of their key cost, at the prices each model's provider publishes.

A cost is worked out when it is asked for, never stored, so every day counted is
priced as on the day the prices were read: after a price changes, the days before
the change are off by the difference. Prices are the published ones for a request
that may run anywhere, so what is particular to a person's own account is in none
of them: a discount, a tax, or what a provider adds for keeping requests in one
country, which its module says beside its prices.
"""

from collections.abc import Mapping
from decimal import Decimal

from job_board.providers.named import PROVIDERS
from job_board.providers.provider import Price

A_MILLION = 1_000_000

PRICES: Mapping[str, Price] = {
    model: price for provider in PROVIDERS.values() for model, price in provider.prices.items()
}
# One day is shown for them all: the day the oldest of them was read.
PRICES_READ_ON = min(provider.prices_read_on for provider in PROVIDERS.values())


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
