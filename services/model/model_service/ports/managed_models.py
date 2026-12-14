"""Admin'in yönettiği modeller. Gerçek hali adapters/managed_models.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from model_service.domain.managed_model import ManagedModel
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
