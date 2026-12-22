"""Katalogdaki fiyatları sağlayıcıların listesiyle karşılaştırır ve günceller (ADR 0019).

Karar kuralları domain/price_change.py'de. Burası listeyi okur, gerekirse ikinci kaynağa bakar ve
kararı yazdırır.
"""

import asyncio
import logging
import uuid
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from model_service.domain.known_model import (
    KnownKind,
    KnownModel,
    PriceSourceUnreachableError,
    bare_name,
)
from model_service.domain.managed_model import PriceAmounts
from model_service.domain.price_change import OpenStatus, WatchedPrice, after_check, first_look
from model_service.ports.known_models import KnownModelSource
from model_service.ports.price_changes import PriceChanges
from model_service.ports.second_prices import SecondPrices

logger = logging.getLogger(__name__)

# LiteLLM listesini altı saatte bir yeniler. Daha sık bakılır ki bekleyen değişiklik doğrulanınca
# ve LiteLLM bir süre kapalı kalınca fiyat çok gecikmesin.
CHECK_EVERY = timedelta(hours=1)


class UpdatePrices:
    def __init__(
        self,
        source: KnownModelSource,
        second: SecondPrices,
        changes: PriceChanges,
        *,
        # False: yeni fiyat kendiliğinden yazılmaz, her değişiklik yöneticiye sorulur.
        can_write: bool,
        every: timedelta = CHECK_EVERY,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._source = source
        self._second = second
        self._changes = changes
        self._can_write = can_write
        self._every = every
        self._clock = clock

    async def serve(self, stop: asyncio.Event) -> None:
        """stop işaretlenene kadar düzenli aralıkla karşılaştırır. Hata verip süreci düşürmez."""
        while not stop.is_set():
            try:
                await self.run_once()
            except Exception as error:
                logger.error("price_update.failed", extra={"error": type(error).__name__})
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), self._every.total_seconds())

    async def run_once(self) -> bool:
        """Bütün modelleri bir kez karşılaştırır. Liste güvenilir değilse hiçbirine bakmaz."""
        known = await self._source.read()
        if not known.is_remote:
            # LiteLLM internete çıkamayınca kendi içindeki eski listeyi verir. Onunla
            # karşılaştırmak fiyatları eskisine döndürürdü.
            logger.error("price_update.list_is_old")
            return False
        listed = {
            (model.provider, bare_name(model.gateway_model_name)): model for model in known.models
        }
        unlisted: list[uuid.UUID] = []
        for watched in await self._changes.watched():
            found = listed.get((watched.provider, bare_name(watched.gateway_model_name)))
            price = _price_of(found, watched.kind)
            if found is None or price is None:
                unlisted.append(watched.model_id)
                continue
            try:
                await self._compare(watched, found.gateway_model_name, price)
            except Exception as error:
                # Bir modelin sorunu diğerlerinin fiyatını durdurmaz.
                logger.error(
                    "price_update.model_failed",
                    extra={"model_id": str(watched.model_id), "error": type(error).__name__},
                )
        await self._changes.mark_checked(unlisted)
        return True

    async def _compare(self, watched: WatchedPrice, name: str, price: PriceAmounts) -> None:
        look = first_look(watched.against(price))
        if look == "same":
            await self._changes.mark_same(watched)
        elif look == "apply":
            await self._apply(watched, price, None)
        elif look == "check":
            await self._check(watched, name, price)
        elif look == "ask":
            await self._changes.hold(watched, price, None, "asking")

    async def _check(self, watched: WatchedPrice, name: str, price: PriceAmounts) -> None:
        try:
            second = await self._second(name, watched.kind)
        except PriceSourceUnreachableError:
            second = None
        now = self._clock()
        waited = now - (watched.open_since or now)
        verdict = after_check(watched.against(price), second, waited)
        if verdict == "apply":
            await self._apply(watched, price, second)
            return
        status: OpenStatus = "asking" if verdict == "ask" else "waiting"
        await self._changes.hold(watched, price, second, status)

    async def _apply(
        self, watched: WatchedPrice, price: PriceAmounts, second: PriceAmounts | None
    ) -> None:
        if not self._can_write:
            await self._changes.hold(watched, price, second, "asking")
            return
        # second yalnızca fiyatı doğruladıysa buraya gelir.
        if await self._changes.apply(watched, price, second, is_confirmed=second is not None):
            logger.info("price_update.applied", extra={"model_id": str(watched.model_id)})


def _price_of(found: KnownModel | None, kind: KnownKind) -> PriceAmounts | None:
    """Listedeki fiyat. Model yoksa ya da fiyatı bizim alanlarımıza tam çevrilemediyse None."""
    if found is None or found.kind != kind or not found.is_price_complete:
        return None
    return found.price
