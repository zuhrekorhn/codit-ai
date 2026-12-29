"""Misafirin yazma ayarı ve günlük sınırları. Gerçek hali adapters/trial_settings.py'de."""

from typing import Protocol

from account_service.domain.block import Actor
from account_service.domain.trial import TrialSettings


class TrialSettingsReader(Protocol):
    async def read(self) -> TrialSettings:
        """Her istekte yeniden okunur, bu yüzden değişiklik hemen geçerli olur."""
        ...


class TrialSettingsStore(TrialSettingsReader, Protocol):
    async def change(self, actor: Actor, settings: TrialSettings) -> None:
        """Değerleri değiştirir ve işlem geçmişine yazar. Değer aynıysa bir şey yazmaz."""
        ...
