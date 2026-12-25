"""Kullanım senaryosu: görselin modelini ve anahtarını seçer, tutarlarını hesaplar."""

import uuid
from dataclasses import replace

from model_service.application.choose_key import KeyChooser
from model_service.domain.image_options import ImageAspect, ImageQuality
from model_service.domain.managed_rule import IMAGE_RULE
from model_service.domain.media_cost import MediaCost, MediaNotAvailableError, media_cost
from model_service.ports.media_catalog import MediaCatalog


class EstimateMedia:
    def __init__(self, catalog: MediaCatalog, keys: KeyChooser) -> None:
        self._catalog = catalog
        self._keys = keys

    async def __call__(
        self,
        model_id: uuid.UUID | None,
        aspect: ImageAspect,
        quality: ImageQuality,
        prompt_bytes: int | None,
        conversation_id: uuid.UUID | None = None,
    ) -> MediaCost:
        """model_id None ise image kuralındaki model kullanılır. Görselde yedek model yoktur.

        Yalnızca tek bir anahtar döner, çünkü görsel isteği hiçbir hatada tekrar edilmez.
        """
        if model_id is None:
            model_id = await self._catalog.rule_model_id(IMAGE_RULE)
            if model_id is None:
                raise MediaNotAvailableError("no_rule")
        model = await self._catalog.model(model_id, (aspect, quality))
        if model is None:
            raise MediaNotAvailableError("missing")
        cost = media_cost(model, prompt_bytes)
        route = next(iter(await self._keys.routes(model, conversation_id)), None)
        if route is None:
            raise MediaNotAvailableError("no_key")
        return replace(cost, gateway_model_name=route.gateway_model_name, key_id=route.key_id)
