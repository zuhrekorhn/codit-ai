"""LiteLLM'in listesinden bağımsız ikinci fiyat kaynağı. Gerçek hali OpenRouter'dır."""

from typing import Protocol

from model_service.domain.known_model import KnownKind
from model_service.domain.managed_model import PriceAmounts


class SecondPrices(Protocol):
    async def __call__(self, gateway_model_name: str, kind: KnownKind) -> PriceAmounts | None:
        """Sağlayıcının kendi fiyatı. Model orada yoksa ya da fiyatı okunamıyorsa None.

        Kaynağa ulaşılamazsa PriceSourceUnreachableError fırlatır.
        """
        ...
