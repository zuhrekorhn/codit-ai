"""Kullanım senaryosu: biten cevabın gerçek maliyetini krediye yansıtmak."""

from billing_service.domain.job_result import JobResult
from billing_service.ports.settlements import Settlements


class SettleJob:
    def __init__(self, settlements: Settlements) -> None:
        self._settlements = settlements

    async def __call__(self, result: JobResult) -> bool:
        return await self._settlements.record(result)
