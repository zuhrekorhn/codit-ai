"""Yöneticinin şikâyetleri okuması ve bakıldı diye işaretlemesi."""

import uuid
from dataclasses import dataclass

from chat_service.domain.report import ReportCount, ReportPosition, Reviewer, StoredReport
from chat_service.ports.message_reports import ReportedMessages


@dataclass(frozen=True)
class ReportPage:
    items: list[StoredReport]
    # Sonraki sayfa bu şikâyetten sonra başlar. None: liste bitti.
    next: ReportPosition | None


class BrowseReports:
    def __init__(self, reports: ReportedMessages) -> None:
        self._reports = reports

    async def page(
        self, *, is_reviewed: bool | None, after: ReportPosition | None, limit: int
    ) -> ReportPage:
        # Bir fazlası istenir. Gelirse arkada en az bir sayfa daha vardır.
        found = await self._reports.latest(is_reviewed=is_reviewed, after=after, limit=limit + 1)
        items = found[:limit]
        has_more = len(found) > limit
        last = ReportPosition(items[-1].created_at, items[-1].message_id) if has_more else None
        return ReportPage(items, last)

    async def counts(self) -> list[ReportCount]:
        return await self._reports.counts()

    async def review(self, reviewer: Reviewer, message_id: uuid.UUID) -> None:
        """Şikâyet yoksa ReportNotFoundError verir."""
        await self._reports.review(reviewer, message_id)
