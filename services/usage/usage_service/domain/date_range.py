"""Raporların tarih aralığı (contracts/openapi/usage.yaml, Tarih aralığı)."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

MAX_DAYS = 92


class InvalidDateRangeError(Exception):
    """İlk gün son günden sonra ya da aralık çok uzun."""


@dataclass(frozen=True)
class DateRange:
    """İstanbul saatine göre günler. İki uç da aralığa dahildir."""

    first: date
    last: date

    def __post_init__(self) -> None:
        if not 0 < self._length <= MAX_DAYS:
            raise InvalidDateRangeError

    @property
    def _length(self) -> int:
        return (self.last - self.first).days + 1

    def days(self) -> Iterator[date]:
        return (self.first + timedelta(days=number) for number in range(self._length))
