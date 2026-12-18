"""Raporların tarih aralığı (contracts/openapi/usage.yaml, Tarih aralığı)."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from usage_service.domain.usage_record import USAGE_TIMEZONE

MAX_DAYS = 92


class InvalidDateRangeError(Exception):
    """İlk gün son günden sonra ya da aralık çok uzun."""


@dataclass(frozen=True)
class DateRange:
    """İstanbul saatine göre günler. İki uç da aralığa dahildir."""

    first: date
    last: date

    def __post_init__(self) -> None:
        # Takvimin son gününün ertesi günü yok, ends_at hesaplanamazdı.
        if not 0 < self._length <= MAX_DAYS or self.last == date.max:
            raise InvalidDateRangeError

    @property
    def _length(self) -> int:
        return (self.last - self.first).days + 1

    @property
    def starts_at(self) -> datetime:
        """İlk günün başladığı an."""
        return datetime.combine(self.first, time(), USAGE_TIMEZONE)

    @property
    def ends_at(self) -> datetime:
        """Son günün bittiği an, yani ertesi günün başı. Bu an aralığa dahil değildir."""
        return datetime.combine(self.last + timedelta(days=1), time(), USAGE_TIMEZONE)

    def days(self) -> Iterator[date]:
        return (self.first + timedelta(days=number) for number in range(self._length))
