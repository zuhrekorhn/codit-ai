"""Kullanım senaryosu: isteğin gideceği anahtarı seçer, çalışmayan anahtarı dinlendirir."""

import logging
import uuid
from typing import Protocol

from model_service.domain.completion import ProviderError
from model_service.domain.key_choice import (
    KEY_ERRORS,
    KEY_REST_SECONDS,
    MODEL_REST_SECONDS,
    KeyRoute,
    key_routes,
)
from model_service.domain.known_model import bare_name
from model_service.domain.provider_key import KEY_PROVIDERS
from model_service.ports.key_choice import KeyRests, LiveKeys

logger = logging.getLogger(__name__)


class CalledModel(Protocol):
    """Anahtarı seçilecek model."""

    @property
    def id(self) -> uuid.UUID: ...

    @property
    def provider(self) -> str: ...

    @property
    def gateway_model_name(self) -> str: ...


class KeyChooser:
    def __init__(self, keys: LiveKeys, rests: KeyRests) -> None:
        self._keys = keys
        self._rests = rests

    async def routes(
        self, model: CalledModel, conversation_id: uuid.UUID | None = None
    ) -> tuple[KeyRoute, ...]:
        """Denenecek anahtarlar, sırasıyla. Boşsa hiçbir anahtar bu modele açık değildir."""
        provider = next((name for name in KEY_PROVIDERS if name == model.provider), None)
        saved = {} if provider is None else await self._keys.live(provider, model.id)
        if not saved:
            # Anahtar listesi henüz hiç açılmamış olabilir. İlk yuva model adını değiştirmez.
            return (KeyRoute(None, model.gateway_model_name),)
        routes = key_routes(saved, model.gateway_model_name, conversation_id)
        ids = [route.key_id for route in routes if route.key_id is not None]
        if len(ids) < 2:
            return tuple(routes)
        resting = await self._rests.resting(ids, bare_name(model.gateway_model_name))
        healthy = [route for route in routes if route.key_id not in resting]
        # Hepsi dinleniyorsa ilki yine denenir, sorun düzelmiş olabilir.
        return tuple(healthy or routes[:1])

    async def first(self, model: CalledModel) -> KeyRoute | None:
        """Sohbete bağlı olmayan işler için sağlam bir anahtar."""
        return next(iter(await self.routes(model)), None)

    async def failed(self, route: KeyRoute, error: ProviderError) -> None:
        """Hata anahtardansa onu dinlendirir. Diğer hatalar anahtar hakkında bir şey söylemez."""
        if route.key_id is None or error.kind not in KEY_ERRORS:
            return
        every_model = error.kind == "key_rejected"
        logger.error(
            "provider_key.rested",
            extra={
                "key_id": str(route.key_id),
                "gateway_model_name": route.gateway_model_name,
                "reason": error.reason,
                "every_model": every_model,
            },
        )
        await self._rests.rest(
            route.key_id,
            None if every_model else bare_name(route.gateway_model_name),
            KEY_REST_SECONDS if every_model else MODEL_REST_SECONDS,
        )
