"""Kullanıcının kredisinden yer ayırma. Faz 5'e kadar adapters/approving_credits.py kullanılır."""

import uuid
from typing import Protocol

from chat_service.domain.owner import Owner


class Credits(Protocol):
    async def reserve(
        self, owner: Owner, answer_id: uuid.UUID, estimated_cost: int
    ) -> uuid.UUID | None:
        """Tahmini maliyet (USD mikro-cent) kadar yer ayırır ve rezervin kimliğini döner."""
        ...

    async def cancel(self, reservation_id: uuid.UUID | None) -> None:
        """Cevap hiç başlamadıysa rezervi geri verir. Biten cevabı billing olaydan öğrenir."""
        ...
