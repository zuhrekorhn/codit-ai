"""Kullanım senaryoları: yöneticinin kredi oranına bakması ve onu değiştirmesi."""

from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.manual_credit import Actor
from billing_service.ports.credit_rate import CreditRateSettings


class ManageCreditRate:
    def __init__(self, settings: CreditRateSettings) -> None:
        self._settings = settings

    async def read(self) -> CreditsPerUsd:
        return await self._settings.read()

    async def change(self, actor: Actor, rate: CreditsPerUsd) -> CreditsPerUsd:
        return await self._settings.change(actor, rate)
