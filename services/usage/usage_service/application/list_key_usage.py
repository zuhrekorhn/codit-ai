"""Kullanım senaryosu: seçilen günlerde her sağlayıcı anahtarı ne harcadı."""

from collections.abc import Sequence

from usage_service.domain.date_range import DateRange
from usage_service.domain.key_usage import KeyUsage
from usage_service.ports.key_reports import KeyReports


class ListKeyUsage:
    def __init__(self, reports: KeyReports) -> None:
        self._reports = reports

    async def __call__(self, days: DateRange) -> Sequence[KeyUsage]:
        return await self._reports.by_key(days)
