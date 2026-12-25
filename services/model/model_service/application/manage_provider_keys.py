"""Admin'in sağlayıcıyı bağlaması, anahtarını değiştirmesi ve kaldırması.

Anahtar LiteLLM'de, denetim kaydı bizim veritabanımızda durur. İkisi tek transaction'a girmez.
Kayıt bu yüzden değişiklikten önce yazılır: LiteLLM değiştirip cevabı yolda kaybolsa bile
değişikliğin kaydı kalır. Değişiklik başarısız olursa ayrıca o da yazılır.
"""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime

from model_service.application.manage_models import ManageModels
from model_service.domain.managed_model import Actor, InvalidFieldError
from model_service.domain.provider_change import ProviderChange
from model_service.domain.provider_key import (
    KEY_PROVIDERS,
    KEY_SLOTS,
    MAX_NAME_LENGTH,
    KeyProvider,
    KeySlot,
    ProviderConnection,
    ProviderKey,
    ProviderKeyNameTakenError,
    ProviderKeysFullError,
    SavedKey,
)
from model_service.ports.provider_keys import (
    KeyAction,
    ProviderKeyCheck,
    ProviderKeyHistory,
    ProviderKeyNames,
    ProviderKeys,
)


class ManageProviderKeys:
    def __init__(
        self,
        keys: ProviderKeys,
        names: ProviderKeyNames,
        check: ProviderKeyCheck,
        history: ProviderKeyHistory,
        models: ManageModels,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._keys = keys
        self._names = names
        self._check = check
        self._history = history
        self._models = models
        self._clock = clock

    async def all(self) -> list[ProviderConnection]:
        found = await self._names.matched(await self._keys.saved())
        return [_connection(provider, found) for provider in KEY_PROVIDERS]

    async def add(
        self, actor: Actor, provider: KeyProvider, name: str, key: ProviderKey
    ) -> ProviderConnection:
        """Anahtarı ilk boş yuvaya yazar. Diğer anahtarlar değişmez."""
        name = name.strip()
        if not 1 <= len(name) <= MAX_NAME_LENGTH:
            raise InvalidFieldError("name")
        found = await self._names.matched(await self._keys.saved())
        slots = [KeySlot(provider, number) for number in KEY_SLOTS]
        if any(slot in found and found[slot].name == name for slot in slots):
            raise ProviderKeyNameTakenError
        free = [slot for slot in slots if slot not in found]
        if not free:
            raise ProviderKeysFullError
        await self._check(provider, key)
        await self._recorded(
            actor, provider, "provider.key_saved", lambda: self._add_to_free(free, name, key)
        )
        return await self._one(provider)

    async def _add_to_free(self, free: list[KeySlot], name: str, key: ProviderKey) -> None:
        for slot in free:
            if await self._keys.add(slot, key, self._clock()):
                # Ad yazılamazsa anahtar kaybolmaz, liste ona "Anahtar 2" gibi bir ad verir.
                await self._names.name(slot, name)
                return
        # Listeye baktıktan sonra başka bir admin son yuvayı doldurdu.
        raise ProviderKeysFullError

    async def connect(
        self, actor: Actor, provider: KeyProvider, key: ProviderKey
    ) -> ProviderConnection:
        """Anahtar önce denenir. Geçersiz anahtar çalışanın yerine geçmez."""
        await self._check(provider, key)
        first = KeySlot(provider, KEY_SLOTS[0])
        await self._recorded(
            actor,
            provider,
            "provider.key_saved",
            lambda: self._keys.save(first, key, self._clock()),
        )
        return await self._one(provider)

    async def disconnect(self, actor: Actor, provider: KeyProvider) -> ProviderChange:
        """Önce modeller kapanır. Biri kuralda kullanılıyorsa hiçbir şey değişmez.

        Anahtar silinemezse modeller kapalı kalır, admin işlemi yeniden dener.
        """
        change = await self._models.close_provider(actor, provider)
        await self._recorded(
            actor, provider, "provider.key_removed", lambda: self._remove_all(provider)
        )
        return change

    async def _remove_all(self, provider: KeyProvider) -> None:
        for number in KEY_SLOTS:
            await self._keys.remove(KeySlot(provider, number))

    async def _one(self, provider: KeyProvider) -> ProviderConnection:
        return _connection(provider, await self._names.matched(await self._keys.saved()))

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


def _connection(provider: KeyProvider, found: Mapping[KeySlot, SavedKey]) -> ProviderConnection:
    slots = [KeySlot(provider, number) for number in KEY_SLOTS]
    return ProviderConnection(provider, tuple(found[slot] for slot in slots if slot in found))
