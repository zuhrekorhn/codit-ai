"""Listelerin isteğe bağlı gün aralığı: from ve to (contracts/openapi/common.yaml).

Kullanım (servisin api katmanında):

    async def list_things(days: Annotated[DayRange, Depends(day_range)]) -> ...:
        # days.since <= zaman < days.until
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Query

from codit_platform.problems import ProblemError

_TIMEZONE = ZoneInfo("Europe/Istanbul")


@dataclass(frozen=True)
class DayRange:
    """since dahil, until hariç. None o tarafta sınır olmadığını söyler."""

    since: datetime | None = None
    until: datetime | None = None


def day_range(
    first: Annotated[date | None, Query(alias="from")] = None,
    last: Annotated[date | None, Query(alias="to")] = None,
) -> DayRange:
    """Günler İstanbul saatine göredir ve ikisi de aralığa dahildir."""
    if first is not None and last is not None and first > last:
        raise _invalid("from")
    try:
        return DayRange(
            None if first is None else datetime.combine(first, time(), _TIMEZONE),
            None if last is None else datetime.combine(last + timedelta(days=1), time(), _TIMEZONE),
        )
    except OverflowError:
        # Takvimin son günü. Ertesi gün hesaplanamaz.
        raise _invalid("to") from None


def _invalid(field: str) -> ProblemError:
    errors = [{"field": field, "code": "invalid"}]
    return ProblemError(422, "validation_failed", extra={"errors": errors})
