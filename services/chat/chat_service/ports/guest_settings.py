"""Misafirin mesaj sınırı. Gerçek hali adapters/guest_settings.py'de (PostgreSQL)."""

from typing import Protocol

from chat_service.domain.guest_settings import GuestSettings, SettingsEditor


class GuestSettingsReader(Protocol):
    async def read(self) -> GuestSettings:
        """Her misafir mesajında yeniden okunur, bu yüzden değişiklik hemen geçerli olur."""
        ...


class GuestSettingsStore(GuestSettingsReader, Protocol):
    async def change(self, editor: SettingsEditor, settings: GuestSettings) -> None:
        """Değeri değiştirir ve işlem geçmişine yazar. Değer aynıysa bir şey yazmaz."""
        ...
