"""Yöneticinin fiyat değişikliklerine verdiği kararlar. Gerçek hali adapters/price_decisions.py'de.

version yöneticinin ekranda gördüğü sürümdür. Değişiklik o zamandan beri değiştiyse ya da
kapandıysa PriceChangeOutdatedError, hiç yoksa PriceChangeNotFoundError fırlatılır.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.price_change import PriceChange


class PriceDecisions(Protocol):
    async def pending(self) -> Sequence[PriceChange]:
        """Görülmemiş ve karar bekleyen değişiklikler, en yeniden eskiye."""
        ...

    async def last_check(self) -> datetime | None:
        """Fiyatların güncel listeyle en son karşılaştırıldığı an. Hiç karşılaştırılmadıysa None."""
        ...

    async def mark_seen(self, actor: Actor, change_id: uuid.UUID, version: int) -> None: ...

    async def apply(self, actor: Actor, change_id: uuid.UUID, version: int) -> None:
        """Bekleyen fiyatı, kararı ve denetim kaydını tek transaction'da yazar."""
        ...

    async def reject(self, actor: Actor, change_id: uuid.UUID, version: int) -> None: ...
