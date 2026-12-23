"""Denemelerin dökümü. Gerçek hali adapters/trial_reports.py'de (PostgreSQL)."""

import uuid
from collections.abc import Collection, Sequence
from typing import Protocol

from usage_service.domain.date_range import DateRange
from usage_service.domain.trial_usage import TrialUsage


class TrialReports(Protocol):
    async def by_work(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> Sequence[TrialUsage]:
        """İşler ve ölçümler, en pahalısı önce. Kullanıcıların istekleri girmez."""
        ...
