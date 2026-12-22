"""Cevap süresi ve hata nedenlerinin SQL'i (ports/performance_reports.py'nin gerçek hali).

Ortanca günlük özetten çıkmaz, bu yüzden ham kayıtlar okunur.
"""

import uuid
from collections.abc import Collection

from psycopg.errors import QueryCanceled
from sqlalchemy import ColumnElement, Date, cast, func, select, text, tuple_
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from usage_service.adapters.model_filter import not_of
from usage_service.adapters.tables import usage_records
from usage_service.domain.date_range import DateRange
from usage_service.domain.performance import (
    FailureCount,
    ModelSpeed,
    PerformanceRows,
    ReportTooSlowError,
    Speed,
)
from usage_service.domain.usage_record import USAGE_TIMEZONE

# Panel cevabı 5 saniye bekler. Vazgeçtiği sorgu veritabanında çalışmayı sürdürmesin.
STATEMENT_TIMEOUT = "1500ms"

_columns = usage_records.c
_IS_CANCELLED = _columns.finish_reason.is_not_distinct_from("cancelled")


def _speed(latency: ColumnElement[int]) -> tuple[ColumnElement[int], ...]:
    return (
        func.count().label("measured_count"),
        func.percentile_disc(0.5).within_group(latency).label("p50_ms"),
        func.percentile_disc(0.95).within_group(latency).label("p95_ms"),
    )


class SqlPerformanceReports:
    def __init__(self, engine: AsyncEngine, *, statement_timeout: str = STATEMENT_TIMEOUT) -> None:
        self._engine = engine
        self._statement_timeout = statement_timeout

    async def read(
        self, days: DateRange, *, without: Collection[uuid.UUID] = ()
    ) -> PerformanceRows:
        chosen = (
            _columns.occurred_at >= days.starts_at,
            _columns.occurred_at < days.ends_at,
            _columns.source != "admin",
            not_of(_columns.model_id, without),
        )
        try:
            async with self._engine.begin() as connection:
                await connection.execute(
                    select(func.set_config("statement_timeout", self._statement_timeout, True))
                )
                return await _read(connection, chosen)
        except OperationalError as error:
            if isinstance(error.orig, QueryCanceled):
                raise ReportTooSlowError from error
            raise


async def _read(
    connection: AsyncConnection, chosen: tuple[ColumnElement[bool], ...]
) -> PerformanceRows:
    # Hata çoğu zaman erken biter, durdurulan cevap yarım kalır. İkisi de süreyi kısa gösterirdi.
    is_measured = (
        _columns.status == "completed",
        ~_IS_CANCELLED,
        _columns.latency_ms.is_not(None),
    )
    measured = (
        select(
            cast(func.timezone(str(USAGE_TIMEZONE), _columns.occurred_at), Date).label("day"),
            _columns.source,
            _columns.latency_ms,
        )
        .where(*chosen, *is_measured)
        .subquery()
        .c
    )
    # day boşsa satır bütün aralığındır.
    speeds = await connection.execute(
        select(measured.day, measured.source, *_speed(measured.latency_ms)).group_by(
            func.grouping_sets(tuple_(measured.source), tuple_(measured.day, measured.source))
        )
    )
    # Yedeğe geçen isteğin süresinde ilk modelin beklemesi de var, yedek model yavaş görünürdü.
    models = await connection.execute(
        select(_columns.model_id, *_speed(_columns.latency_ms))
        .where(*chosen, *is_measured, _columns.fallback_from_model_id.is_(None))
        .group_by(_columns.model_id)
        .order_by(text("measured_count DESC"), _columns.model_id)
    )
    failures = await connection.execute(
        select(_columns.model_id, _columns.error_code, func.count().label("count"))
        .where(*chosen, _columns.status == "failed")
        .group_by(_columns.model_id, _columns.error_code)
        .order_by(text("count DESC"), _columns.error_code, _columns.model_id)
    )
    cancelled = await connection.scalar(
        select(func.count()).select_from(usage_records).where(*chosen, _IS_CANCELLED)
    )
    by_day = {(day, source): Speed(*speed) for day, source, *speed in speeds}
    return PerformanceRows(
        totals={source: speed for (day, source), speed in by_day.items() if day is None},
        days={key: speed for key, speed in by_day.items() if key[0] is not None},
        models=tuple(ModelSpeed(**row) for row in models.mappings()),
        failures=tuple(FailureCount(**row) for row in failures.mappings()),
        cancelled_count=cancelled or 0,
    )
