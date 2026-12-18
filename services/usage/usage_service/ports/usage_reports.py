"""Yöneticinin raporları için okuma. Gerçek hali adapters/usage_reports.py'de (PostgreSQL)."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from usage_service.domain.date_range import DateRange
from usage_service.domain.usage_summary import DayModelUsage


class UsageReports(Protocol):
    async def by_day_and_model(self, days: DateRange) -> Sequence[DayModelUsage]:
        """Aralıkta kaydı olan her gün ve model için bir satır."""
        ...

    async def last_record_at(self) -> datetime | None:
        """En yeni kaydın zamanı. Hiç kayıt yoksa None."""
        ...
