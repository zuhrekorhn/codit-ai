"""Çalışma alanlarına göre kullanım. Gerçek hali adapters/workspace_reports.py'de (PostgreSQL)."""

import uuid
from collections.abc import Collection
from typing import Protocol

from usage_service.domain.date_range import DateRange
from usage_service.domain.workspace_usage import WorkspaceRows


class WorkspaceReports(Protocol):
    async def by_workspace(
        self, days: DateRange, *, without: Collection[uuid.UUID] = (), limit: int
    ) -> WorkspaceRows:
        """En çok istek yapan limit kadar üye ve türlerin toplamı. Yönetici denemeleri girmez."""
        ...
