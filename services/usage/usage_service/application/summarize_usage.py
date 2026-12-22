"""Kullanım senaryosu: seçilen günlerin harcama özeti."""

import uuid
from collections.abc import Collection

from usage_service.domain.date_range import DateRange
from usage_service.domain.usage_summary import UsageSummary, summarize
from usage_service.ports.usage_reports import UsageReports


class SummarizeUsage:
    def __init__(self, reports: UsageReports) -> None:
        self._reports = reports

    async def __call__(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> UsageSummary:
        rows = await self._reports.by_day_and_model(days, without=without)
        return summarize(days, rows, await self._reports.last_record_at())
