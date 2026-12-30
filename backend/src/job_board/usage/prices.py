"""What a person's use of their key cost, at the prices each model's provider publishes.

A cost is never stored, so every day counted is priced as on the day the prices were
read: after a price changes, the days before the change are off by the difference.
Nothing particular to a person's own account is in the prices: a discount, a tax, or
what a provider adds for keeping requests in one country.
"""

from collections.abc import Mapping
from decimal import Decimal

from job_board.providers.named import PROVIDERS
from job_board.providers.provider import Price

A_MILLION = 1_000_000

PRICES: Mapping[str, Price] = {
    model: price for provider in PROVIDERS.values() for model, price in provider.prices.items()
}


def cost_in_cents(
    model: str, *, plain: int, cache_read: int, cache_write: int, output: int
) -> Decimal | None:
    """Unrounded, or None for a model with no price here."""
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
