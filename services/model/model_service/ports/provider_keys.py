"""Sağlayıcı anahtarlarının saklandığı yer, denenmesi ve kaydı."""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Literal, Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.provider_key import KeyProvider, KeySlot, ProviderKey, SavedKey

KeyAction = Literal[
    "provider.key_saved",
    "provider.key_renamed",
    "provider.key_opened",
    "provider.key_closed",
    "provider.key_removed",
    "provider.key_model_opened",
    "provider.key_model_closed",
    "provider.key_change_failed",
]


class ProviderKeys(Protocol):
    """Gerçek hali adapters/litellm_provider_keys.py'de. Anahtar yazılır ama geri okunmaz."""

    async def saved(self) -> Mapping[KeySlot, datetime | None]:
        """Dolu yuvalar ve anahtarın kaydedildiği zaman."""
        ...

    async def holder(self, provider: KeyProvider, key: ProviderKey) -> KeySlot | None:
        """Aynı anahtarın kayıtlı olduğu yuva. Hiçbirinde yoksa None."""
        ...

    async def add(self, slot: KeySlot, key: ProviderKey, at: datetime) -> bool:
        """Anahtarı boş yuvaya yazar. Yuva o sırada dolduysa dokunmaz ve False döner."""
        ...

    async def save(self, slot: KeySlot, key: ProviderKey, at: datetime) -> None:
        """Anahtarı yazar, varsa eskisinin yerine geçer."""
        ...

    async def remove(self, slot: KeySlot) -> None:
        """Anahtar zaten yoksa da başarılı sayılır."""
        ...


class ProviderKeyNames(Protocol):
    """Gerçek hali adapters/provider_key_names.py'de. Anahtarların kimliği ve adı."""

    async def matched(self, saved: Mapping[KeySlot, datetime | None]) -> Mapping[KeySlot, SavedKey]:
        """Kaydı LiteLLM'deki dolu yuvalara uydurur ve anahtarları döner.

        Adı olmayan anahtara ad verir, LiteLLM'de kalmayanı kaldırılmış sayar.
        """
        ...

    async def name(self, slot: KeySlot, name: str) -> None:
        """Yuvadaki anahtarın adını yazar."""
        ...

    async def set_active(self, slot: KeySlot, *, is_active: bool) -> None: ...

    async def closed_models(self) -> Mapping[uuid.UUID, frozenset[uuid.UUID]]:
        """Anahtarın kimliğine göre, yöneticinin o anahtarda kapattığı modeller."""
        ...

    async def set_model_open(
        self, key_id: uuid.UUID, model_id: uuid.UUID, *, is_open: bool
    ) -> None: ...


class KeyModels(Protocol):
    """Gerçek hali adapters/litellm_key_models.py'de."""

    async def opened(self) -> Mapping[KeySlot, frozenset[str]]:
        """Her yuvadaki anahtarın açtığı modellerin öneksiz adları."""
        ...


class ProviderKeyCheck(Protocol):
    """Gerçek hali adapters/provider_key_check.py'de."""

    async def __call__(self, provider: KeyProvider, key: ProviderKey) -> None:
        """Anahtarı sağlayıcının ücretsiz bir ucuyla dener.

        Geçersizse ProviderKeyRejectedError, sorulamadıysa ProviderUnreachableError fırlatır.
        """
        ...


class ProviderKeyHistory(Protocol):
    """Gerçek hali adapters/provider_key_history.py'de (denetim kaydı)."""

    async def record(
        self,
        actor: Actor,
        provider: KeyProvider,
        action: KeyAction,
        key_name: str | None = None,
        model_name: str | None = None,
    ) -> None:
        """key_name işlemin hangi anahtara yapıldığını söyler, ad değiştiyse yeni addır.
        model_name yalnızca anahtarda tek bir model açılıp kapatılınca doludur."""
        ...
