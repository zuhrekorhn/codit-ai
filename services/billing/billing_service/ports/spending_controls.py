"""Günlük sınırlar ve bugünün sayacı. Gerçek hali adapters/spending_controls.py'de (PostgreSQL)."""

from datetime import date
from typing import Protocol

from billing_service.domain.daily_spending import DayStatus, SpendingLimits
from billing_service.domain.manual_credit import Actor


class SpendingControls(Protocol):
    async def status(self, day: date) -> DayStatus: ...

    async def change_limits(self, actor: Actor, limits: SpendingLimits, day: date) -> DayStatus:
        """Sınırları ve denetim kaydını birlikte yazar. Değer değişmediyse kayıt yazmaz."""
        ...
