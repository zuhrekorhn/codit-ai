"""Bir sağlayıcının modellerini birlikte kapatma ve açma kuralları."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from model_service.domain.known_model import bare_name
from model_service.domain.managed_model import ManagedModel
from model_service.domain.model_change import (
    ImageOptionsIncompleteError,
    activated,
    deactivated,
)


class ProviderInUseError(Exception):
    """Sağlayıcının bazı modelleri kurallarda kullanılıyor, hiçbiri kapatılmadı."""

    def __init__(self, models: tuple[ManagedModel, ...]) -> None:
        super().__init__(", ".join(model.code for model in models))
        self.models = models


class ModelsWouldCloseError(Exception):
    """Anahtar kapanırsa bu modeller çalışmaz. Yönetici onaylamadan hiçbir şey değişmez."""

    def __init__(self, models: tuple[ManagedModel, ...]) -> None:
        super().__init__(", ".join(model.code for model in models))
        self.models = models


@dataclass(frozen=True)
class ProviderChange:
    """Değişen modellerin yeni hali ve açılamayanlar."""

    changed: tuple[ManagedModel, ...]
    # Boyut tablosu hazır olmayan görsel modelleri.
    skipped: tuple[uuid.UUID, ...] = ()


def provider_closed(models: Sequence[ManagedModel], now: datetime) -> ProviderChange:
    """Aktif modelleri kapatır ve işaretler. Test durumundakiler ve zaten kapalı olanlar kalır."""
    active = [model for model in models if model.status == "active"]
    used = tuple(model for model in active if model.used_in_rules)
    if used:
        raise ProviderInUseError(used)
    return ProviderChange(
        tuple(replace(deactivated(model, now), closed_with_provider=True) for model in active)
    )


def provider_opened(models: Sequence[ManagedModel], now: datetime) -> ProviderChange:
    """Yalnızca birlikte kapatılanları açar. Açılamayan model diğerlerini durdurmaz."""
    changed: list[ManagedModel] = []
    skipped: list[uuid.UUID] = []
    for model in models:
        if not model.closed_with_provider:
            continue
        try:
            changed.append(activated(model, now))
        except ImageOptionsIncompleteError:
            skipped.append(model.id)
    return ProviderChange(tuple(changed), tuple(skipped))


def only_opened_by(
    key_id: uuid.UUID,
    active_keys: Collection[uuid.UUID],
    opened: Mapping[uuid.UUID, Collection[str]],
    models: Sequence[ManagedModel],
) -> tuple[ManagedModel, ...]:
    """Bu anahtar kapanınca çalışmayacak açık modeller.

    opened her anahtarın açtığı modellerin öneksiz adlarıdır. Bu anahtarın listesi okunamadıysa
    başka anahtarın açtığı görülmeyen her model sayılır, yönetici uyarısız kalmaz.
    """
    if key_id not in active_keys:
        return ()
    active = [model for model in models if model.status == "active"]
    others = [other for other in active_keys if other != key_id]
    still_open = {name for other in others for name in opened.get(other, ())}
    mine = opened.get(key_id, ()) if others else ()
    return tuple(
        model
        for model in active
        if (name := bare_name(model.gateway_model_name)) not in still_open
        and (not mine or name in mine)
    )
