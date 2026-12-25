"""Kullanım senaryosu: biten bir isteği ham kayda ve günlük özete yazar."""

import logging

from usage_service.domain.usage_record import UsageRecord
from usage_service.ports.usage_records import UsageRecords

logger = logging.getLogger(__name__)


class RecordUsage:
    def __init__(self, records: UsageRecords) -> None:
        self._records = records

    async def __call__(self, record: UsageRecord) -> None:
        if not await self._records.add(record):
            # Aynı olay buraya gelmez, onu tüketici eler. Bu, aynı mesaj için yazılmış ikinci
            # bir olaydır. chat her cevap için tek olay yazdığından olmaması gerekir.
            logger.error(
                "usage.already_recorded",
                extra={"source": record.source, "ref_id": str(record.ref_id)},
            )
            return
        await self._records.add_to_day(record)
        await self._records.add_to_keys(record)
