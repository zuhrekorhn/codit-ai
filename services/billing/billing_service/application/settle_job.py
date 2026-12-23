"""Kullanım senaryosu: biten işin gerçek maliyetini krediye yansıtmak."""

from billing_service.domain.job_result import JobResult, SiteCost
from billing_service.ports.settlements import Settlements


class SettleJob:
    def __init__(self, settlements: Settlements) -> None:
        self._settlements = settlements

    async def __call__(self, result: JobResult) -> bool:
        return await self._settlements.record(result)

    async def count_site_cost(self, cost: SiteCost) -> None:
        if cost.cost:
            await self._settlements.add_site_cost(cost)

    async def close_unstarted(self, result: JobResult) -> None:
        """Rezervi hiç açılamadan biten iş. Rezerv sonradan gelirse açılmasın diye iz kalır.

        İz yazılamadıysa rezerv arada açılmıştır, o zaman sonuç ona yazılır ve rezerv kapanır.
        """
        if await self._settlements.record(result):
            return
        if await self._settlements.leave_trace(result.source, result.ref_id):
            return
        await self._settlements.record(result)
