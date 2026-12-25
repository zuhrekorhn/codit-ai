"""Admin'in sağlayıcıyı bağlaması, anahtarını değiştirmesi ve kaldırması.

Anahtar LiteLLM'de, denetim kaydı bizim veritabanımızda durur. İkisi tek transaction'a girmez.
Kayıt bu yüzden değişiklikten önce yazılır: LiteLLM değiştirip cevabı yolda kaybolsa bile
değişikliğin kaydı kalır. Değişiklik başarısız olursa ayrıca o da yazılır.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime

from model_service.application.manage_models import ManageModels
from model_service.domain.known_model import bare_name
from model_service.domain.managed_model import (
    Actor,
    InvalidFieldError,
    ManagedModel,
    ModelNotFoundError,
)
from model_service.domain.provider_change import (
    ModelNotOpenedError,
    ModelsWouldCloseError,
    ProviderChange,
    only_opened_by,
)
from model_service.domain.provider_key import (
    KEY_PROVIDERS,
    KEY_SLOTS,
    MAX_NAME_LENGTH,
    KeyAccess,
    KeyChanges,
    KeyProvider,
    KeySlot,
    ProviderConnection,
    ProviderKey,
    ProviderKeyAlreadySavedError,
    ProviderKeyNameTakenError,
    ProviderKeyNotFoundError,
    ProviderKeysFullError,
    SavedKey,
)
from model_service.ports.key_choice import KeyRests
from model_service.ports.provider_keys import (
    KeyAction,
    KeyModels,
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
        key_models: KeyModels,
        rests: KeyRests,
        check: ProviderKeyCheck,
        history: ProviderKeyHistory,
        models: ManageModels,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._keys = keys
        self._names = names
        self._key_models = key_models
        self._rests = rests
        self._check = check
        self._history = history
        self._models = models
        self._clock = clock

    async def all(self) -> list[ProviderConnection]:
        found = await self._all_found()
        return [_connection(provider, found) for provider in KEY_PROVIDERS]

    async def add(
        self, actor: Actor, provider: KeyProvider, name: str, key: ProviderKey
    ) -> ProviderConnection:
        """Anahtarı ilk boş yuvaya yazar. Diğer anahtarlar değişmez."""
        await self._free_for(provider, name, key)
        await self._check(provider, key)
        # Sağlayıcı cevap verene kadar başka bir istek aynı anahtarı ya da adı yazmış olabilir.
        name, free = await self._free_for(provider, name, key)
        await self._recorded(
            actor, provider, "provider.key_saved", lambda: self._add_to_free(free, name, key), name
        )
        return await self._one(provider)

    async def _free_for(
        self, provider: KeyProvider, name: str, key: ProviderKey
    ) -> tuple[str, list[KeySlot]]:
        """Yeni anahtarın adı ve girebileceği yuvalar. Eklenemeyecekse hata fırlatır."""
        found = await self._found(provider)
        name = _checked_name(name, found.values())
        free = [slot for slot in _slots(provider) if slot not in found]
        if not free:
            raise ProviderKeysFullError
        await self._not_saved_elsewhere(provider, key)
        return name, free

    async def _try(self, provider: KeyProvider, key: ProviderKey, own: KeySlot) -> None:
        await self._not_saved_elsewhere(provider, key, own)
        await self._check(provider, key)

    async def _not_saved_elsewhere(
        self, provider: KeyProvider, key: ProviderKey, own: KeySlot | None = None
    ) -> None:
        """Anahtar own yuvasında zaten varsa yeniden yazılabilir, başka yuvadaysa reddedilir.

        İki yuvada duran tek anahtar yedek sayılmaz, iptal olunca ikisi birden durur.
        """
        if await self._keys.holder(provider, key) not in (None, own):
            raise ProviderKeyAlreadySavedError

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
        first = KeySlot(provider, KEY_SLOTS[0])
        await self._try(provider, key, first)
        await self._recorded(
            actor,
            provider,
            "provider.key_saved",
            lambda: self._keys.save(first, key, self._clock()),
        )
        found = await self._found(provider)
        if first in found:
            await self._rests.wake(found[first].id)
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
        for slot in _slots(provider):
            await self._keys.remove(slot)

    async def update(
        self,
        actor: Actor,
        provider: KeyProvider,
        key_id: uuid.UUID,
        changes: KeyChanges,
        *,
        close_models: bool,
    ) -> ProviderConnection:
        """Reddedilebilecek her şey önce denetlenir, sonra değişiklikler sırayla yazılır."""
        found = await self._found(provider)
        slot = _slot_of(key_id, found)
        saved = found[slot]
        others = [key for key in found.values() if key.id != key_id]
        name = saved.name if changes.name is None else _checked_name(changes.name, others)
        if changes.key is not None:
            await self._try(provider, changes.key, slot)
        if changes.is_active is False:
            await self._close_models_of(actor, slot, found, close_models=close_models)
        if name != saved.name:
            await self._recorded(
                actor, provider, "provider.key_renamed", lambda: self._names.name(slot, name), name
            )
        if (key := changes.key) is not None:
            await self._recorded(
                actor,
                provider,
                "provider.key_saved",
                lambda: self._keys.save(slot, key, self._clock()),
                name,
            )
            # Eski anahtarın hatası yenisini bekletmesin.
            await self._rests.wake(key_id)
        if (is_active := changes.is_active) is not None and is_active != saved.is_active:
            await self._recorded(
                actor,
                provider,
                "provider.key_opened" if is_active else "provider.key_closed",
                lambda: self._names.set_active(slot, is_active=is_active),
                name,
            )
            # Bakiyeyi yükleyip anahtarı yeniden açan yönetici dinlenmenin bitmesini beklemesin.
            await self._rests.wake(key_id)
        return await self._one(provider)

    async def remove(
        self, actor: Actor, provider: KeyProvider, key_id: uuid.UUID, *, close_models: bool
    ) -> ProviderConnection:
        """Tek bir anahtarı siler. Diğer anahtarlar değişmez."""
        found = await self._found(provider)
        slot = _slot_of(key_id, found)
        await self._close_models_of(actor, slot, found, close_models=close_models)
        await self._recorded(
            actor,
            provider,
            "provider.key_removed",
            lambda: self._keys.remove(slot),
            found[slot].name,
        )
        return await self._one(provider)

    async def models_of(self, provider: KeyProvider) -> list[KeyAccess]:
        """Her anahtarın açtığı ve yöneticinin orada kapattığı katalog modelleri."""
        found = await self._found(provider)
        opened = await self._key_models.opened()
        closed = await self._names.closed_models()
        models = await self._catalog(provider)
        return [
            KeyAccess(
                key.id,
                tuple(model.id for model in models if _opens(opened.get(slot, ()), model)),
                tuple(model.id for model in models if model.id in closed.get(key.id, ())),
            )
            for slot, key in found.items()
        ]

    async def set_model(
        self,
        actor: Actor,
        provider: KeyProvider,
        key_id: uuid.UUID,
        model_id: uuid.UUID,
        *,
        is_open: bool,
        close_models: bool,
    ) -> None:
        """Modeli yalnızca bu anahtarda açar ya da kapatır. Diğer anahtarlar değişmez."""
        found = await self._found(provider)
        slot = _slot_of(key_id, found)
        model = next((one for one in await self._catalog(provider) if one.id == model_id), None)
        if model is None:
            raise ModelNotFoundError
        closed = await self._names.closed_models()
        if is_open == (model_id not in closed.get(key_id, ())):
            return
        if not is_open:
            await self._close_lost(actor, slot, found, [model], close_models=close_models)
        elif not _opens((await self._key_models.opened()).get(slot, ()), model):
            raise ModelNotOpenedError
        await self._recorded(
            actor,
            provider,
            "provider.key_model_opened" if is_open else "provider.key_model_closed",
            lambda: self._names.set_model_open(key_id, model_id, is_open=is_open),
            found[slot].name,
            model.display_name,
        )

    async def _close_models_of(
        self, actor: Actor, slot: KeySlot, found: Mapping[KeySlot, SavedKey], *, close_models: bool
    ) -> None:
        models = await self._catalog(slot.provider)
        await self._close_lost(actor, slot, found, models, close_models=close_models)

    async def _close_lost(
        self,
        actor: Actor,
        slot: KeySlot,
        found: Mapping[KeySlot, SavedKey],
        models: list[ManagedModel],
        *,
        close_models: bool,
    ) -> None:
        """Bu anahtar olmadan çalışmayacak modelleri kapatır, onay yoksa hata fırlatır."""
        opened = await self._key_models.opened()
        lost = only_opened_by(
            found[slot].id,
            [key.id for key in found.values() if key.is_active],
            {key.id: opened.get(other, frozenset()) for other, key in found.items()},
            await self._names.closed_models(),
            models,
        )
        if lost and not close_models:
            raise ModelsWouldCloseError(lost)
        if lost:
            await self._models.close_some(actor, slot.provider, {model.id for model in lost})

    async def _catalog(self, provider: KeyProvider) -> list[ManagedModel]:
        models = await self._models.all(status=None, kind=None)
        return [model for model in models if model.provider == provider]

    async def _all_found(self) -> dict[KeySlot, SavedKey]:
        found = await self._names.matched(await self._keys.saved())
        refused = await self._rests.refused([key.id for key in found.values()])
        return {slot: replace(key, is_refused=key.id in refused) for slot, key in found.items()}

    async def _found(self, provider: KeyProvider) -> dict[KeySlot, SavedKey]:
        """Sağlayıcının anahtarları, yuva sırasıyla."""
        found = await self._all_found()
        return {slot: found[slot] for slot in _slots(provider) if slot in found}

    async def _one(self, provider: KeyProvider) -> ProviderConnection:
        return ProviderConnection(provider, tuple((await self._found(provider)).values()))

    async def _recorded(
        self,
        actor: Actor,
        provider: KeyProvider,
        action: KeyAction,
        change: Callable[[], Awaitable[None]],
        key_name: str | None = None,
        model_name: str | None = None,
    ) -> None:
        await self._history.record(actor, provider, action, key_name, model_name)
        try:
            await change()
        except Exception:
            await self._history.record(
                actor, provider, "provider.key_change_failed", key_name, model_name
            )
            raise


def _opens(names: Collection[str], model: ManagedModel) -> bool:
    return bare_name(model.gateway_model_name) in names


def _connection(provider: KeyProvider, found: Mapping[KeySlot, SavedKey]) -> ProviderConnection:
    return ProviderConnection(
        provider, tuple(found[slot] for slot in _slots(provider) if slot in found)
    )


def _slots(provider: KeyProvider) -> list[KeySlot]:
    return [KeySlot(provider, number) for number in KEY_SLOTS]


def _slot_of(key_id: uuid.UUID, found: Mapping[KeySlot, SavedKey]) -> KeySlot:
    for slot, key in found.items():
        if key.id == key_id:
            return slot
    raise ProviderKeyNotFoundError


def _checked_name(name: str, others: Iterable[SavedKey]) -> str:
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        raise InvalidFieldError("name")
    if any(key.name == name for key in others):
        raise ProviderKeyNameTakenError
    return name
