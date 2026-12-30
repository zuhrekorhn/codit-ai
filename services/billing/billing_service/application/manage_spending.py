"""Kullanım senaryoları: yöneticinin günlük sınırlara ve bugünün durumuna bakması, değiştirmesi."""

from datetime import UTC, date, datetime

from billing_service.domain.daily_spending import DayStatus, LimitChange, spending_day
from billing_service.domain.manual_credit import Actor
from billing_service.ports.spending_controls import SpendingControls


class ManageSpending:
    def __init__(self, controls: SpendingControls) -> None:
        self._controls = controls

    async def status(self) -> DayStatus:
        return await self._controls.status(_today())

    async def change_limits(
        self, actor: Actor, change: LimitChange, seen_at: datetime
    ) -> DayStatus:
        change.check_order()
        return await self._controls.change_limits(actor, change, seen_at=seen_at, day=_today())


def _today() -> date:
    return spending_day(datetime.now(UTC))
