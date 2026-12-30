"""Günlük sınırlar ve bugünün sayacı. Gerçek hali adapters/spending_controls.py'de (PostgreSQL)."""

from datetime import date, datetime
from typing import Protocol

from billing_service.domain.daily_spending import DayStatus, LimitChange
from billing_service.domain.manual_credit import Actor


class SpendingControls(Protocol):
    async def status(self, day: date) -> DayStatus: ...

    async def change_limits(
        self, actor: Actor, change: LimitChange, *, seen_at: datetime, day: date
    ) -> DayStatus:
        """Sınırları ve denetim kaydını birlikte yazar. Değer değişmediyse hiçbir şey yazmaz.

        seen_at, yöneticinin gördüğü sınırların değiştiği andır. Sınırlar ondan sonra değiştiyse
        LimitsChangedError fırlatır.
        """
        ...
