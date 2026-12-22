"""Yöneticinin raporları için okuma. Gerçek hali adapters/usage_reports.py'de (PostgreSQL)."""

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Protocol

from usage_service.domain.date_range import DateRange
from usage_service.domain.usage_summary import DayModelUsage


class UsageReports(Protocol):
    async def by_day_and_model(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> Sequence[DayModelUsage]:
        """Aralıkta kaydı olan her gün ve model için bir satır. without'taki modeller gelmez."""
        ...

    async def last_record_at(self) -> datetime | None:
        """En yeni kaydın zamanı. Hiç kayıt yoksa None."""
        ...
