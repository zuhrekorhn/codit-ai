"""Kullanım senaryosu: görselin modelini seçer, fiyat kopyasını ve tutarları hesaplar."""

import uuid

from model_service.domain.image_options import ImageAspect, ImageQuality
from model_service.domain.managed_rule import IMAGE_RULE
from model_service.domain.media_cost import MediaCost, MediaNotAvailableError, media_cost
from model_service.ports.media_catalog import MediaCatalog


class EstimateMedia:
    def __init__(self, catalog: MediaCatalog) -> None:
        self._catalog = catalog

    async def __call__(
        self,
        model_id: uuid.UUID | None,
        aspect: ImageAspect,
        quality: ImageQuality,
        prompt_bytes: int | None,
    ) -> MediaCost:
        """model_id None ise image kuralındaki model kullanılır. Görselde yedek model yoktur."""
        if model_id is None:
            model_id = await self._catalog.rule_model_id(IMAGE_RULE)
            if model_id is None:
                raise MediaNotAvailableError("no_rule")
        return media_cost(await self._catalog.model(model_id, (aspect, quality)), prompt_bytes)
