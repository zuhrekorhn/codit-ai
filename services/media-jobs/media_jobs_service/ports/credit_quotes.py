"""Bir tutarın kredi karşılığı billing'den (billing.yaml, quoteCost).

Gerçek hali adapters/billing_quotes.py'de.
"""

from typing import Protocol


class CreditQuotes(Protocol):
    async def to_millicredits(self, cost: int) -> int:
        """cost USD mikro-cent'tir. UnavailableError verebilir."""
        ...
