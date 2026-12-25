"""Anahtar seçiminin baktığı kayıtlar."""

import uuid
from collections.abc import Collection, Mapping
from typing import Protocol

from model_service.domain.provider_key import KeyProvider, KeySlot, SavedKey


class LiveKeys(Protocol):
    """Gerçek hali adapters/provider_key_names.py'de."""

    async def live(self, provider: KeyProvider, model_id: uuid.UUID) -> Mapping[KeySlot, SavedKey]:
        """Sağlayıcının kaldırılmamış anahtarları. Kapalı olanlar da gelir, saved_at boştur.

        Yöneticinin bu modelde kapattığı anahtar da kapalı görünür.
        """
        ...


class KeyRests(Protocol):
    """Bir süre denenmeyecek anahtarlar. Gerçek hali adapters/key_rests.py'de.

    Kayda ulaşılamazsa hata fırlatmaz ve anahtarlar sağlam sayılır, cevap bunun için durmaz.
    """

    async def resting(self, key_ids: Collection[uuid.UUID], model: str) -> Collection[uuid.UUID]:
        """Bu modelde şu an denenmeyecek anahtarlar."""
        ...

    async def refused(self, key_ids: Collection[uuid.UUID]) -> Collection[uuid.UUID]:
        """Sağlayıcının reddettiği, bu yüzden hiçbir modelde denenmeyen anahtarlar."""
        ...

    async def rest(self, key_id: uuid.UUID, model: str | None, seconds: int) -> None:
        """model None ise anahtar bütün modellerde dinlenir."""
        ...

    async def wake(self, key_id: uuid.UUID) -> None:
        """Anahtarın bütün dinlenmelerini siler."""
        ...
