"""Kullanıcının modelleri görmesi: seçebileceği modeller ve eski cevaplardaki modeller."""

import uuid

from model_service.domain.managed_model import ManagedModel, ModelNotFoundError
from model_service.ports.managed_models import ManagedModels


class BrowseModels:
    def __init__(self, models: ManagedModels) -> None:
        self._models = models

    async def selectable(self) -> list[ManagedModel]:
        """Sohbette seçilebilen modeller, ekranda görünen ada göre sıralı."""
        found = await self._models.all(status="active", kind="text")
        return sorted(found, key=lambda model: model.display_name.casefold())

    async def once_active(self, model_id: uuid.UUID) -> ManagedModel:
        """Kapatılmış modeli de verir. Hiç açılmamış model kullanıcı için yoktur."""
        model = await self._models.get(model_id)
        if model.activated_at is None:
            raise ModelNotFoundError
        return model
