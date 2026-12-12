"""Model kataloğu ve yönlendirme kuralları. Gerçek hali adapters/catalog.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from model_service.domain.selection import CatalogModel, RoutingRule


class Catalog(Protocol):
    async def model(self, model_id: uuid.UUID) -> CatalogModel | None:
        """Modeli fiyatlarıyla bulur. Pasif ve test durumundaki modeli de döner."""
        ...

    async def rule(self, task_type: str) -> RoutingRule | None:
        """Görev türünün kuralını, modelleri ve fiyatlarıyla bulur."""
        ...
