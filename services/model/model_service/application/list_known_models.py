"""Admin'in kataloğa ekleyebileceği modeller."""

from datetime import datetime

from model_service.domain.known_model import ListedModel, bare_name
from model_service.ports.known_models import KnownModelSource
from model_service.ports.managed_models import ManagedModels


class ListKnownModels:
    def __init__(self, source: KnownModelSource, models: ManagedModels) -> None:
        self._source = source
        self._models = models

    async def __call__(self) -> tuple[list[ListedModel], datetime | None]:
        """Modeller ve fiyat listesinin yüklendiği zaman."""
        known = await self._source.read()
        catalog = {
            (model.provider, bare_name(model.gateway_model_name)): model.id
            for model in await self._models.all(status=None, kind=None)
        }
        listed = [
            ListedModel(model, catalog.get((model.provider, bare_name(model.gateway_model_name))))
            for model in known.models
        ]
        return listed, known.prices_loaded_at
