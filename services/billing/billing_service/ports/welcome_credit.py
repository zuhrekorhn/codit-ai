"""Hoş geldin kredisinin ayarı. Gerçek hali adapters/welcome_credit.py'de (PostgreSQL)."""

from typing import Protocol

from billing_service.domain.manual_credit import Actor
from billing_service.domain.welcome_credit import WelcomeCredit


class WelcomeCreditSettings(Protocol):
    async def read(self) -> WelcomeCredit: ...

    async def change(self, actor: Actor, setting: WelcomeCredit) -> WelcomeCredit:
        """Ayarı ve denetim kaydını birlikte yazar. Değer değişmediyse kayıt yazmaz.

        Oran, ayardakinden farklıysa CreditRateChangedError fırlatır.
        """
        ...
