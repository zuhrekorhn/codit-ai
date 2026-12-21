"""Görsel oluşturmadan önce yaklaşık kredi (media-jobs.yaml, estimateMedia).

Tutarı model hesaplar, krediye billing çevirir. Bu servis çeviri oranını bilmez. Arayüz
seçeneklerin hepsini bir kerede sorduğu için cevap kısa süre önbellekte tutulur.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from media_jobs_service.ports.credit_quotes import CreditQuotes
from media_jobs_service.ports.media_costs import MediaCosts

# Fiyat değişince arayüz en geç bu kadar eski tutarı gösterir. İş açılırken fiyat yeniden okunur.
CACHE_FOR = timedelta(minutes=1)
# model_id kullanıcıdan gelir. Önbellek her kimlik için büyümesin.
CACHE_SIZE = 64


@dataclass(frozen=True)
class MediaEstimate:
    model_id: uuid.UUID
    aspect: str
    quality: str
    estimated_cost: int
    estimated_millicredits: int
    max_reserved_cost: int
    max_reserved_millicredits: int


type _Key = tuple[uuid.UUID | None, str, str]


class EstimateMedia:
    def __init__(
        self, costs: MediaCosts, quotes: CreditQuotes, *, now: Callable[[], datetime]
    ) -> None:
        self._costs = costs
        self._quotes = quotes
        self._now = now
        self._cache: dict[_Key, tuple[datetime, MediaEstimate]] = {}

    async def __call__(
        self, model_id: uuid.UUID | None, aspect: str, quality: str
    ) -> MediaEstimate:
        """ModelNotAvailableError ya da UnavailableError verebilir. Hatalar önbelleğe girmez."""
        key = (model_id, aspect, quality)
        cached = self._cache.get(key)
        if cached is not None and self._now() - cached[0] < CACHE_FOR:
            return cached[1]
        estimate = await self._estimate(model_id, aspect, quality)
        if len(self._cache) >= CACHE_SIZE:
            self._cache.clear()
        self._cache[key] = (self._now(), estimate)
        return estimate

    async def _estimate(
        self, model_id: uuid.UUID | None, aspect: str, quality: str
    ) -> MediaEstimate:
        # Metnin uzunluğu bilinmiyor. model en uzun metinle hesaplar, estimated_cost bu yüzden
        # açılabilecek en büyük rezervdir. typical_cost kısa bir metnin tutarıdır.
        cost = await self._costs.estimate(model_id, {"aspect": aspect, "quality": quality}, None)
        typical, max_reserved = cost.price.typical_cost, cost.price.estimated_cost
        return MediaEstimate(
            model_id=cost.model_id,
            aspect=aspect,
            quality=quality,
            estimated_cost=typical,
            estimated_millicredits=await self._quotes.to_millicredits(typical),
            max_reserved_cost=max_reserved,
            max_reserved_millicredits=await self._quotes.to_millicredits(max_reserved),
        )
