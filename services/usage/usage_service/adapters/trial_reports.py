"""Denemelerin dökümünün SQL'i (ports/trial_reports.py'nin gerçek hali)."""

import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import BigInteger, any_, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.model_filter import not_of
from usage_service.adapters.tables import usage_records
from usage_service.adapters.usage_requests import ORIGIN
from usage_service.domain.cost import UNKNOWN_COST
from usage_service.domain.date_range import DateRange
from usage_service.domain.trial_usage import TrialUsage

_columns = usage_records.c


class SqlTrialReports:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def by_work(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> Sequence[TrialUsage]:
        origin = ORIGIN.label("origin")
        # PostgreSQL bigint toplamını numeric döner, Python'da Decimal olurdu.
        sums = [
            cast(func.coalesce(func.sum(column), 0), BigInteger).label(name)
            for name, column in (
                ("input_tokens", _columns.input_tokens),
                ("output_tokens", _columns.output_tokens),
                ("total_cost", _columns.cost),
            )
        ]
        query = (
            select(
                origin,
                _columns.run_name,
                func.count().label("request_count"),
                func.count().filter(_columns.status == "failed").label("failed_count"),
                func.count()
                .filter(literal(UNKNOWN_COST) == any_(_columns.cost_notes))
                .label("unknown_cost_count"),
                *sums,
                func.min(_columns.occurred_at).label("first_at"),
                func.max(_columns.occurred_at).label("last_at"),
            )
            .where(
                _columns.source == "admin",
                _columns.occurred_at >= days.starts_at,
                _columns.occurred_at < days.ends_at,
                not_of(_columns.model_id, without),
            )
            .group_by(origin, _columns.run_name)
            .order_by(sums[-1].desc(), origin, _columns.run_name)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).mappings().all()
        return [TrialUsage(**row) for row in rows]
