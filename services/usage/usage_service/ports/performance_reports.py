"""Cevap süresi ve hata nedenleri için okuma. Gerçek hali adapters/performance_reports.py'de."""

import uuid
from collections.abc import Collection
from typing import Protocol

from usage_service.domain.date_range import DateRange
from usage_service.domain.performance import PerformanceRows


class PerformanceReports(Protocol):
    async def read(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> PerformanceRows:
        """without'taki modeller hiçbir sayıya girmez.

        Süre sınırında bitmezse ReportTooSlowError fırlatır.
        """
        ...
