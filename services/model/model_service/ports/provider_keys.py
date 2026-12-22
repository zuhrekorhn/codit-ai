"""Sağlayıcı anahtarlarının saklandığı yer, denenmesi ve kaydı."""

from collections.abc import Mapping
from datetime import datetime
from typing import Literal, Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.provider_key import KeyProvider, ProviderKey

KeyAction = Literal["provider.key_saved", "provider.key_removed", "provider.key_change_failed"]


class ProviderKeys(Protocol):
    """Gerçek hali adapters/litellm_provider_keys.py'de. Anahtar yazılır ama geri okunmaz."""

    async def connected(self) -> Mapping[KeyProvider, datetime | None]:
        """Anahtarı kayıtlı sağlayıcılar ve anahtarın kaydedildiği zaman."""
        ...

    async def save(self, provider: KeyProvider, key: ProviderKey, at: datetime) -> None:
        """Anahtarı yazar, varsa eskisinin yerine geçer."""
        ...

    async def remove(self, provider: KeyProvider) -> None:
        """Anahtar zaten yoksa da başarılı sayılır."""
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

    async def record(self, actor: Actor, provider: KeyProvider, action: KeyAction) -> None: ...
