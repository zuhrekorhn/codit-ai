"""Kullanım senaryosu: seçilen günlerin cevap süreleri ve hata nedenleri."""

import uuid
from collections.abc import Collection

from usage_service.domain.date_range import DateRange
from usage_service.domain.performance import DaySpeed, Performance, Speed, SpeedBySource
from usage_service.ports.performance_reports import PerformanceReports


class MeasurePerformance:
    def __init__(self, reports: PerformanceReports) -> None:
        self._reports = reports

    async def __call__(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> Performance:
        rows = await self._reports.read(days, without=without)
        return Performance(
            totals=SpeedBySource(
                chat=rows.totals.get("chat", Speed()), media=rows.totals.get("media", Speed())
            ),
            days=tuple(
                DaySpeed(
                    date=day,
                    chat=rows.days.get((day, "chat"), Speed()),
                    media=rows.days.get((day, "media"), Speed()),
                )
                for day in days.days()
            ),
            models=rows.models,
            failures=rows.failures,
            cancelled_count=rows.cancelled_count,
        )
