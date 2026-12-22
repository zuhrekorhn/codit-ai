"""Admin'in sağlayıcıyı bağlaması, anahtarını değiştirmesi ve kaldırması.

Anahtar LiteLLM'de, denetim kaydı bizim veritabanımızda durur. İkisi tek transaction'a girmez.
Kayıt bu yüzden değişiklikten önce yazılır: LiteLLM değiştirip cevabı yolda kaybolsa bile
değişikliğin kaydı kalır. Değişiklik başarısız olursa ayrıca o da yazılır.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from model_service.application.manage_models import ManageModels
from model_service.domain.managed_model import Actor
from model_service.domain.provider_change import ProviderChange
from model_service.domain.provider_key import (
    KEY_PROVIDERS,
    KeyProvider,
    ProviderConnection,
    ProviderKey,
)
from model_service.ports.provider_keys import (
    KeyAction,
    ProviderKeyCheck,
    ProviderKeyHistory,
    ProviderKeys,
)


class ManageProviderKeys:
    def __init__(
        self,
        keys: ProviderKeys,
        check: ProviderKeyCheck,
        history: ProviderKeyHistory,
        models: ManageModels,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._keys = keys
        self._check = check
        self._history = history
        self._models = models
        self._clock = clock

    async def all(self) -> list[ProviderConnection]:
        connected = await self._keys.connected()
        return [
            ProviderConnection(provider, provider in connected, connected.get(provider))
            for provider in KEY_PROVIDERS
        ]

    async def connect(
        self, actor: Actor, provider: KeyProvider, key: ProviderKey
    ) -> ProviderConnection:
        """Anahtar önce denenir. Geçersiz anahtar çalışanın yerine geçmez."""
        await self._check(provider, key)
        now = self._clock()
        await self._recorded(
            actor, provider, "provider.key_saved", lambda: self._keys.save(provider, key, now)
        )
        return ProviderConnection(provider, True, now)

    async def disconnect(self, actor: Actor, provider: KeyProvider) -> ProviderChange:
        """Önce modeller kapanır. Biri kuralda kullanılıyorsa hiçbir şey değişmez.

        Anahtar silinemezse modeller kapalı kalır, admin işlemi yeniden dener.
        """
        change = await self._models.close_provider(actor, provider)
        await self._recorded(
            actor, provider, "provider.key_removed", lambda: self._keys.remove(provider)
        )
        return change

    async def _recorded(
        self,
        actor: Actor,
        provider: KeyProvider,
        action: KeyAction,
        change: Callable[[], Awaitable[None]],
    ) -> None:
        await self._history.record(actor, provider, action)
        try:
            await change()
        except Exception:
            await self._history.record(actor, provider, "provider.key_change_failed")
            raise
