"""Kullanım senaryosu: seçilen günlerde denemelere ve kontrollere ne harcandı."""

import uuid
from collections.abc import Collection, Sequence

from usage_service.domain.date_range import DateRange
from usage_service.domain.trial_usage import TrialUsage
from usage_service.ports.trial_reports import TrialReports


class ListTrialUsage:
    def __init__(self, reports: TrialReports) -> None:
        self._reports = reports

    async def __call__(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> Sequence[TrialUsage]:
        return await self._reports.by_work(days, without=without)
