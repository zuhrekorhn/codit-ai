"""Saatlik yükleme sınırı. Gerçek hali adapters/sql_upload_settings.py'de (PostgreSQL)."""

from typing import Protocol

from media_jobs_service.domain.upload_settings import SettingsEditor, UploadSettings


class UploadSettingsReader(Protocol):
    async def read(self) -> UploadSettings:
        """Her yüklemede yeniden okunur, bu yüzden değişiklik hemen geçerli olur."""
        ...


class UploadSettingsStore(UploadSettingsReader, Protocol):
    async def change(self, editor: SettingsEditor, settings: UploadSettings) -> None:
        """Değeri değiştirir ve işlem geçmişine yazar. Değer aynıysa bir şey yazmaz."""
        ...
