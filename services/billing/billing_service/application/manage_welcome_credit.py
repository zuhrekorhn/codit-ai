"""Kullanım senaryoları: yöneticinin hoş geldin kredisine bakması ve onu değiştirmesi."""

from billing_service.domain.manual_credit import Actor
from billing_service.domain.welcome_credit import WelcomeCredit
from billing_service.ports.welcome_credit import WelcomeCreditSettings


class ManageWelcomeCredit:
    def __init__(self, settings: WelcomeCreditSettings) -> None:
        self._settings = settings

    async def read(self) -> WelcomeCredit:
        return await self._settings.read()

    async def change(self, actor: Actor, setting: WelcomeCredit) -> WelcomeCredit:
        return await self._settings.change(actor, setting)
