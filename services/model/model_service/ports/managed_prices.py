"""Admin'in yönettiği fiyatlar. Gerçek hali adapters/managed_prices.py'de (PostgreSQL)."""

import uuid
from datetime import datetime
from typing import Protocol

from model_service.domain.managed_model import Actor, Price, PriceAmounts
from model_service.domain.price_history import PriceState


class ManagedPrices(Protocol):
    async def history(self, model_id: uuid.UUID) -> list[tuple[Price, PriceState]]:
        """Modelin bütün fiyatları, en yeni başlangıç önce.

        Model yoksa ModelNotFoundError fırlatır.
        """
        ...

    async def add(
        self, actor: Actor, model_id: uuid.UUID, amounts: PriceAmounts, valid_from: datetime
    ) -> Price:
        """Fiyatı ve denetim kaydını tek transaction'da yazar.

        Model yoksa ModelNotFoundError, fiyat modelin türüne uymuyorsa KindMismatchError,
        aynı anda başlayan fiyat varsa PriceExistsError fırlatır.
        """
        ...

    async def delete(self, actor: Actor, model_id: uuid.UUID, price_id: uuid.UUID) -> None:
        """Henüz başlamamış fiyatı siler ve denetim kaydını aynı transaction'da yazar.

        Modelin böyle bir fiyatı yoksa PriceNotFoundError, fiyat başlamışsa
        PriceAlreadyEffectiveError fırlatır.
        """
        ...
