"""Biten işlerin kaydı. Gerçek hali adapters/settlements.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from billing_service.domain.job_result import JobResult, SiteCost
from billing_service.domain.reservation import ReservationSource


class Settlements(Protocol):
    async def record(self, result: JobResult) -> bool:
        """Harcamayı yazar, biten cevabın kredisini düşer, hata verenin rezervini kapatır.

        Aynı işin sonucu ikinci kez gelirse bir şey değişmez. İşin kaydı yoksa False döner.
        """
        ...

    async def add_site_cost(self, cost: SiteCost) -> None:
        """Tutarı günün toplamına ekler. Aynı istek ikinci kez gelirse bir şey değişmez."""
        ...

    async def leave_trace(self, source: ReservationSource, ref_id: uuid.UUID) -> bool:
        """İşin kaydı yoksa iptal izi yazar, sonradan gelen rezerv açılmaz.

        Kayıt varsa ya da arada açıldıysa dokunmaz ve False döner.
        """
        ...
