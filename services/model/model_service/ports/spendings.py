"""Cevapların harcama kaydı. Gerçek hali adapters/spendings.py'de (Redis)."""

import uuid
from typing import Protocol

from model_service.domain.spending import CompletionSpending


class SpendingsUnavailableError(Exception):
    """Kayda ulaşılamadı. Harcama yazılamadı ya da okunamadı."""


class CompletionSpendings(Protocol):
    async def save(self, message_id: uuid.UUID, spending: CompletionSpending) -> None:
        """Cevabın harcamasını yazar, önceki kaydın yerine geçer."""
        ...

    async def load(self, message_id: uuid.UUID) -> CompletionSpending | None:
        """Kayıt yoksa None. O zaman harcama 0 değil, bilinmiyor demektir."""
        ...
