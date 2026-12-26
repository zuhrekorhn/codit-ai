"""Biten cevapların düşünme sayıları. Gerçek hali adapters/thinking_counts.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from model_service.domain.selection import ReasoningEffort


class ThinkingCountsUnavailableError(Exception):
    """Sayı yazılamadı."""


class ThinkingCounts(Protocol):
    async def add(self, model_id: uuid.UUID, effort: ReasoningEffort, tokens: int) -> None:
        """Bir cevabın düşünme token'larını bugünün toplamına ekler."""
        ...
