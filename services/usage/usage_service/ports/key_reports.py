"""Anahtar başına harcamanın okunması. Gerçek hali adapters/key_reports.py'de (PostgreSQL)."""

from collections.abc import Sequence
from typing import Protocol

from usage_service.domain.date_range import DateRange
from usage_service.domain.key_usage import KeyUsage


class KeyReports(Protocol):
    async def by_key(self, days: DateRange) -> Sequence[KeyUsage]:
        """Aralıkta harcaması olan anahtarlar, en pahalısı önce."""
        ...
