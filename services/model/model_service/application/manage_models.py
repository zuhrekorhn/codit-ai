"""Admin'in model kataloğunu yönetmesi."""

import uuid
from collections.abc import Callable, Collection
from datetime import UTC, datetime

from model_service.domain.image_options import ImageOption
from model_service.domain.managed_model import Actor, ManagedModel, NewModel, Provider
from model_service.domain.model_change import (
    ModelChanges,
    activated,
    changed,
    deactivated,
    with_image_options,
)
from model_service.domain.provider_change import (
    ProviderChange,
    provider_closed,
    provider_opened,
)
from model_service.domain.selection import ModelKind, ModelStatus
from model_service.ports.managed_models import ManagedModels


class ManageModels:
    def __init__(
        self,
        models: ManagedModels,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._models = models
        self._clock = clock

    async def all(
        self, *, status: ModelStatus | None, kind: ModelKind | None
    ) -> list[ManagedModel]:
        return await self._models.all(status=status, kind=kind)

    async def one(self, model_id: uuid.UUID) -> ManagedModel:
        return await self._models.get(model_id)

    async def create(self, actor: Actor, model: NewModel) -> ManagedModel:
        return await self._models.add(actor, model)

    async def update(
        self, actor: Actor, model_id: uuid.UUID, changes: ModelChanges
    ) -> ManagedModel:
        return await self._models.change(
            actor, model_id, "model.updated", lambda model: changed(model, changes)
        )

    async def set_image_options(
        self, actor: Actor, model_id: uuid.UUID, rows: list[ImageOption]
    ) -> ManagedModel:
        return await self._models.change(
            actor,
            model_id,
            "model.image_options_changed",
            lambda model: with_image_options(model, rows),
        )

    async def activate(self, actor: Actor, model_id: uuid.UUID) -> ManagedModel:
        return await self._models.change(
            actor, model_id, "model.activated", lambda model: activated(model, self._clock())
        )

    async def deactivate(self, actor: Actor, model_id: uuid.UUID) -> ManagedModel:
        return await self._models.change(
            actor, model_id, "model.deactivated", lambda model: deactivated(model, self._clock())
        )

    async def close_some(
        self, actor: Actor, provider: Provider, model_ids: Collection[uuid.UUID]
    ) -> ProviderChange:
        """Verilen modelleri kapatır. Biri kuralda kullanılıyorsa hiçbiri kapanmaz."""
        return await self._models.change_provider(
            actor,
            provider,
            "model.deactivated",
            lambda found: provider_closed(
                [model for model in found if model.id in model_ids], self._clock()
            ),
        )

    async def open_provider(self, actor: Actor, provider: Provider) -> ProviderChange:
        return await self._models.change_provider(
            actor, provider, "model.activated", lambda found: provider_opened(found, self._clock())
        )

    async def close_provider(self, actor: Actor, provider: Provider) -> ProviderChange:
        return await self._models.change_provider(
            actor,
            provider,
            "model.deactivated",
            lambda found: provider_closed(found, self._clock()),
        )
