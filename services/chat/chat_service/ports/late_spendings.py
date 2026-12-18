"""Harcaması öğrenilmeyi bekleyen hata olayları. Gerçek hali adapters/late_spendings.py'de."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from chat_service.domain.completion import AnswerSpending


@dataclass(frozen=True)
class WaitingSpending:
    event_id: uuid.UUID
    answer_id: uuid.UUID
    # Cevabın kapanmasından bu yana geçen süre.
    age: timedelta


class LateSpendings(Protocol):
    async def find_waiting(self) -> Sequence[WaitingSpending]:
        """En eskiden başlayarak bir turluk olay. Süresi dolan olay artık beklemez."""
        ...

    async def release(self, event_id: uuid.UUID, spending: AnswerSpending | None) -> bool:
        """Olayı gönderilmek üzere bırakır. spending None ise tutar "bilinmiyor" kalır.

        Olay artık beklemiyorsa hiçbir şey yazmaz ve False döner.
        """
        ...
