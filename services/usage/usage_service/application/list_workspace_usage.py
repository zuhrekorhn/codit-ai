"""Kullanım senaryosu: seçilen günlerde kim ne kadar kullandı."""

import uuid
from collections.abc import Collection

from usage_service.domain.date_range import DateRange
from usage_service.domain.workspace_usage import MAX_MEMBERS, WorkspaceUsage, with_others
from usage_service.ports.workspace_reports import WorkspaceReports


class ListWorkspaceUsage:
    def __init__(self, reports: WorkspaceReports) -> None:
        self._reports = reports

    async def __call__(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> WorkspaceUsage:
        return with_others(
            await self._reports.by_workspace(days, without=without, limit=MAX_MEMBERS)
        )
