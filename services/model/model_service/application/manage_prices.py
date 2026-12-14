"""Admin'in model fiyatlarını yönetmesi."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from model_service.domain.managed_model import Actor, Price, PriceAmounts
from model_service.domain.price_history import PriceState, start_of
from model_service.ports.managed_prices import ManagedPrices


class ManagePrices:
    def __init__(
        self,
        prices: ManagedPrices,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._prices = prices
        self._clock = clock

    async def history(self, model_id: uuid.UUID) -> list[tuple[Price, PriceState]]:
        return await self._prices.history(model_id)

    async def add(
        self,
        actor: Actor,
        model_id: uuid.UUID,
        amounts: PriceAmounts,
        valid_from: datetime | None,
    ) -> Price:
        return await self._prices.add(actor, model_id, amounts, start_of(valid_from, self._clock()))

    async def delete(self, actor: Actor, model_id: uuid.UUID, price_id: uuid.UUID) -> None:
        await self._prices.delete(actor, model_id, price_id)
