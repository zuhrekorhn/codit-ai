"""Görsel tahmini için katalog. Gerçek hali adapters/media_catalog.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from model_service.domain.image_options import OptionKey
from model_service.domain.media_cost import MediaModel


class MediaCatalog(Protocol):
    async def rule_model_id(self, task_type: str) -> uuid.UUID | None:
        """Görev türünün kuralındaki birinci model. Kural yoksa None."""
        ...

    async def model(self, model_id: uuid.UUID, key: OptionKey) -> MediaModel | None:
        """Modeli şu anki fiyatı ve boyut tablosunun bu satırıyla bulur. Model yoksa None."""
        ...
