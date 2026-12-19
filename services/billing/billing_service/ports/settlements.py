"""Biten işlerin kaydı. Gerçek hali adapters/settlements.py'de (PostgreSQL)."""

from typing import Protocol

from billing_service.domain.job_result import JobResult


class Settlements(Protocol):
    async def record(self, result: JobResult) -> bool:
        """Harcamayı yazar, biten cevabın kredisini düşer, hata verenin rezervini kapatır.

        Aynı işin sonucu ikinci kez gelirse bir şey değişmez. İşin kaydı yoksa False döner.
        """
        ...
