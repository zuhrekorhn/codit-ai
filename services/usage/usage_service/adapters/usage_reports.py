"""Raporların SQL'i (ports/usage_reports.py'nin gerçek hali)."""

import uuid
from collections.abc import Collection
from datetime import datetime

from sqlalchemy import BigInteger, ColumnElement, cast, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.model_filter import not_of
from usage_service.adapters.tables import usage_daily, usage_records
from usage_service.domain.date_range import DateRange
from usage_service.domain.usage_record import ADMIN_WORKSPACE_ID
from usage_service.domain.usage_summary import DayModelUsage

_BY_ADMIN = usage_daily.c.workspace_id.is_not_distinct_from(ADMIN_WORKSPACE_ID)


def _sum(name: str, *, of: ColumnElement[bool] | None = None) -> ColumnElement[int]:
    """Sütunun toplamı. of verilirse yalnızca o koşula uyan satırlar toplanır."""
    total = func.sum(usage_daily.c[name])
    chosen = total if of is None else func.coalesce(total.filter(of), 0)
    # PostgreSQL bigint toplamını numeric döner, Python'da Decimal olurdu.
    return cast(chosen, BigInteger)


class SqlUsageReports:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def by_day_and_model(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> list[DayModelUsage]:
        group = (usage_daily.c.usage_date, usage_daily.c.model_id)
        query = (
            select(
                usage_daily.c.usage_date.label("date"),
                usage_daily.c.model_id,
                _sum("request_count", of=~_BY_ADMIN).label("request_count"),
                _sum("failed_count", of=~_BY_ADMIN).label("failed_count"),
                _sum("request_count", of=_BY_ADMIN).label("admin_count"),
                _sum("total_cost", of=_BY_ADMIN).label("admin_cost"),
                *(
                    # Soru setleri aynı metni art arda sorar, önbellek oranını yükseltirdi.
                    _sum(name, of=~_BY_ADMIN).label(name)
                    for name in (
                        "cacheable_input_tokens",
                        "cached_input_tokens",
                        "cache_write_tokens",
                        "cache_saving",
                    )
                ),
                *(
                    _sum(name).label(name)
                    for name in (
                        "input_tokens",
                        "output_tokens",
                        "total_cost",
                        "platform_cost",
                        "estimated_cost",
                        "unknown_cost_count",
                        "media_count",
                        "web_search_calls",
                        "web_search_cost",
                    )
                ),
            )
            .where(
                usage_daily.c.usage_date.between(days.first, days.last),
                not_of(usage_daily.c.model_id, without),
            )
            .group_by(*group)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).mappings().all()
        return [DayModelUsage(**row) for row in rows]

    async def last_record_at(self) -> datetime | None:
        query = select(func.max(usage_records.c.occurred_at))
        async with self._engine.connect() as connection:
            latest: datetime | None = await connection.scalar(query)
        return latest
