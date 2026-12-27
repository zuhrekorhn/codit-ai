"""Kredi oranının ayarı. Gerçek hali adapters/credit_rate.py'de (PostgreSQL)."""

from typing import Protocol

from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.manual_credit import Actor


class CreditRateSettings(Protocol):
    async def read(self) -> CreditsPerUsd: ...

    async def change(self, actor: Actor, rate: CreditsPerUsd) -> CreditsPerUsd:
        """Oranı ve denetim kaydını birlikte yazar. Oran değişmediyse kayıt yazmaz."""
        ...
