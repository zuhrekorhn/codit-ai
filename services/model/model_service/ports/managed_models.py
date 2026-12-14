"""Admin'in yönettiği modeller. Gerçek hali adapters/managed_models.py'de (PostgreSQL)."""

import uuid
from collections.abc import Callable
from typing import Protocol

from model_service.domain.managed_model import Actor, ManagedModel, NewModel
from model_service.domain.selection import ModelKind, ModelStatus


class ManagedModels(Protocol):
    async def all(
        self, *, status: ModelStatus | None, kind: ModelKind | None
    ) -> list[ManagedModel]:
        """Modelleri koda göre sıralı verir. None verilen süzgeç uygulanmaz."""
        ...

    async def get(self, model_id: uuid.UUID) -> ManagedModel:
        """Model yoksa ModelNotFoundError fırlatır."""
        ...

    async def add(self, actor: Actor, model: NewModel) -> ManagedModel:
        """Modeli test durumunda, ilk fiyatı ve denetim kaydıyla tek transaction'da yazar.

        Aynı adla model varsa ModelCodeTakenError ya da GatewayModelTakenError fırlatır.
        """
        ...

    async def change(
        self,
        actor: Actor,
        model_id: uuid.UUID,
        action: str,
        apply: Callable[[ManagedModel], ManagedModel],
    ) -> ManagedModel:
        """Modeli kilitler, apply'ın döndürdüğü hale getirir ve action adıyla kayda yazar.

        apply aynı modeli dönerse hiçbir şey yazılmaz, hata fırlatırsa hiçbir şey değişmez.
        Model yoksa ModelNotFoundError, geçit adı doluysa GatewayModelTakenError fırlatır.
        """
        ...
