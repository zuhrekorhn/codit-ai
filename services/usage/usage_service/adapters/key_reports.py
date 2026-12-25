"""Anahtar başına harcamanın SQL'i (ports/key_reports.py'nin gerçek hali)."""

from sqlalchemy import BigInteger, cast, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import usage_daily_keys
from usage_service.domain.date_range import DateRange
from usage_service.domain.key_usage import KeyUsage


class SqlKeyReports:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def by_key(self, days: DateRange) -> list[KeyUsage]:
        column = usage_daily_keys.c
        # PostgreSQL bigint toplamını numeric döner, Python'da Decimal olurdu.
        total = cast(func.sum(column.total_cost), BigInteger).label("total_cost")
        query = (
            select(column.key_id, total)
            .where(column.usage_date.between(days.first, days.last))
            .group_by(column.key_id)
            .order_by(total.desc(), column.key_id)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [KeyUsage(row.key_id, row.total_cost) for row in rows]
