"""Listedeki fiyat değişikliklerinin kaydı. Gerçek hali adapters/price_changes.py'de (PostgreSQL).

Yazan işler, model okunduktan sonra değiştiyse hiçbir şey yazmaz ve False döner. Yönetici aynı
anda fiyat girdiyse onunki geçerlidir, liste sonraki turda yeni fiyatla karşılaştırılır.
"""

import uuid
from collections.abc import Sequence
from typing import Protocol

from model_service.domain.managed_model import PriceAmounts
from model_service.domain.price_change import OpenStatus, WatchedPrice


class PriceChanges(Protocol):
    async def watched(self) -> Sequence[WatchedPrice]:
        """LiteLLM'den geçen gerçek modeller. Kapalı olanlar da gelir, açılınca fiyatı doğrudur."""
        ...

    async def mark_checked(self, unlisted: Sequence[uuid.UUID]) -> None:
        """Fiyatlar güncel listeyle karşılaştırıldı.

        unlisted: fiyatı listede bulunamayan ya da okunamayan modeller.
        """
        ...

    async def mark_same(self, watched: WatchedPrice) -> bool:
        """Fiyat listeyle aynı. Karar bekleyen değişiklik varsa kapanır."""
        ...

    async def apply(
        self,
        watched: WatchedPrice,
        listed: PriceAmounts,
        second: PriceAmounts | None,
        *,
        is_confirmed: bool,
    ) -> bool:
        """Yeni fiyatı, değişikliği ve denetim kaydını tek transaction'da yazar."""
        ...

    async def hold(
        self,
        watched: WatchedPrice,
        listed: PriceAmounts,
        second: PriceAmounts | None,
        status: OpenStatus,
    ) -> bool:
        """Değişikliği karar bekleyen olarak yazar. Eski fiyat geçerli kalır."""
        ...
