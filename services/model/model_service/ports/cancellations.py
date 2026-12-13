"""Durdurulması istenen cevapların kaydı. Gerçek hali adapters/cancellations.py'de (Redis)."""

import uuid
from typing import Protocol


class CancellationsUnavailableError(Exception):
    """Kayda ulaşılamadı. Durdurma yazılamadı ya da istenip istenmediği bilinmiyor."""


class CompletionCancellations(Protocol):
    async def request(self, message_id: uuid.UUID) -> None:
        """Durdurma işaretini koyar. Cevap başlamamış ya da çoktan bitmiş olabilir."""
        ...

    async def requested(self, message_id: uuid.UUID) -> bool:
        """Cevabı üreten süreç bununla işaretin konup konmadığına bakar."""
        ...
