"""Admin'in model kataloğunu yönetmesi."""

import uuid

from model_service.domain.managed_model import ManagedModel
from model_service.domain.selection import ModelKind, ModelStatus
from model_service.ports.managed_models import ManagedModels


class ManageModels:
    def __init__(self, models: ManagedModels) -> None:
        self._models = models

    async def all(
        self, *, status: ModelStatus | None, kind: ModelKind | None
    ) -> list[ManagedModel]:
        return await self._models.all(status=status, kind=kind)

    async def one(self, model_id: uuid.UUID) -> ManagedModel:
        return await self._models.get(model_id)
