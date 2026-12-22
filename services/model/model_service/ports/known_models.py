"""Sağlayıcıların modellerini ve fiyatlarını veren kaynak. Gerçek hali LiteLLM'dir."""

from typing import Protocol

from model_service.domain.known_model import KnownModels


class KnownModelSource(Protocol):
    async def read(self) -> KnownModels:
        """Kaynağa ulaşılamazsa hata fırlatır ve istek 503 service_unavailable ile biter."""
        ...
