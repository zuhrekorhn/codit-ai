"""Günün harcama sayacı (tbl_daily_spending).

Bütün istekler günün aynı satırını bekler. Bu yüzden sayaç her transaction'ın son adımıdır.
"""

import logging
import uuid
from datetime import date, datetime

from sqlalchemy import Column, ColumnElement, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from billing_service.adapters.tables import daily_spending, spending_limits, spendings
from billing_service.domain.daily_spending import (
    FreeAllowance,
    SpendingChange,
    SpendingLimits,
    Usage,
    refusal,
)

logger = logging.getLogger(__name__)


async def read_limits(connection: AsyncConnection, *, for_update: bool = False) -> SpendingLimits:
    query = select(spending_limits)
    if for_update:
        query = query.with_for_update()
    row = (await connection.execute(query)).one()
    return SpendingLimits(
        row.total_limit_cost,
        row.free_limit_cost,
        row.free_workspace_limit_cost,
        row.max_open_answers,
        row.workspace_share_percent,
    )


async def count_open(connection: AsyncConnection, workspace_id: uuid.UUID, moment: datetime) -> int:
    """Çalışma alanında şu an süren iş. Alanın kilidi alınmış olmalıdır.

    Güne bakılmaz, gece yarısından önce başlayan cevap da sürüyor olabilir. Sonucu gelmeden süresi
    dolan iş sayılmaz.
    """
    job = spendings.c
    query = select(func.count()).where(
        job.workspace_id == workspace_id, job.status == "open", job.expires_at > moment
    )
    return (await connection.execute(query)).scalar_one()


async def workspace_usage(
    connection: AsyncConnection, workspace_id: uuid.UUID, day: date, moment: datetime
) -> tuple[Usage, Usage]:
    """Çalışma alanının o günkü bütün kullanımı ve ücretsiz kısmı. Alanın kilidi alınmış olmalıdır.

    Tahminler harcama sayılmaz. Sonucu gelmeden süresi dolan iş de sayılmaz. Yoksa tek bir arıza
    üyeyi gün sonuna kadar durdurabilirdi.
    """
    job = spendings.c
    is_held = (job.status == "open") & (job.expires_at > moment)
    query = select(
        func.coalesce(func.sum(job.reported_cost), 0),
        func.coalesce(func.sum(job.estimated_cost).filter(is_held), 0),
        func.coalesce(func.sum(job.reported_cost).filter(job.is_free), 0),
        func.coalesce(func.sum(job.estimated_cost).filter(is_held & job.is_free), 0),
    ).where(job.workspace_id == workspace_id, job.day == day)
    # SUM bigint sütunda numeric döner.
    spent, reserved, free_spent, free_reserved = map(int, (await connection.execute(query)).one())
    return Usage(spent, reserved), Usage(free_spent, free_reserved)


async def hold(
    connection: AsyncConnection,
    change: SpendingChange,
    moment: datetime,
    *,
    allowance: FreeAllowance | None,
) -> None:
    """Günün sayacında yer ayırır. Yer yoksa SpendingRefusedError verir, çağıran geri alınmalıdır.

    Denetim ile artırma tek bir UPDATE'tir. Ayrı olsalardı aynı anda gelen iki istek aynı boş
    yeri görüp sınırı birlikte aşardı. Transaction'ın son adımı olmalıdır.
    """
    await open_day(connection, change.day)
    day, limit, needed = daily_spending.c, spending_limits.c, change.reserved
    if allowance is None or not allowance.is_busy:
        statement = (
            update(daily_spending)
            .where(
                day.day == change.day,
                day.total_spent_cost < limit.total_limit_cost,
                day.total_spent_cost + day.total_reserved_cost + needed <= limit.total_limit_cost,
                or_(
                    literal(not change.is_free),
                    (day.free_spent_cost < limit.free_limit_cost)
                    & (
                        day.free_spent_cost + day.free_reserved_cost + needed
                        <= limit.free_limit_cost
                    ),
                ),
            )
            .values(total_reserved_cost=day.total_reserved_cost + needed)
        )
        if change.is_free:
            statement = statement.values(free_reserved_cost=day.free_reserved_cost + needed)
        if (await connection.execute(statement)).rowcount:
            return
    row = (await connection.execute(select(daily_spending).where(day.day == change.day))).one()
    raise refusal(
        total=Usage(row.total_spent_cost, row.total_reserved_cost),
        free=Usage(row.free_spent_cost, row.free_reserved_cost) if change.is_free else None,
        limits=await read_limits(connection),
        needed=needed,
        moment=moment,
        allowance=allowance,
    )


async def open_day(connection: AsyncConnection, day: date) -> None:
    """Günün satırı yoksa sıfırla açar."""
    await connection.execute(insert(daily_spending).values(day=day).on_conflict_do_nothing())


async def change_day(connection: AsyncConnection, change: SpendingChange) -> None:
    """Sayacı değiştirir. Transaction'ın son adımı olmalıdır."""
    await open_day(connection, change.day)
    columns = daily_spending.c
    amounts: dict[Column[int], int] = {
        columns.total_reserved_cost: change.reserved,
        columns.total_spent_cost: change.spent,
    }
    if change.is_free:
        amounts |= {
            columns.free_reserved_cost: change.reserved,
            columns.free_spent_cost: change.spent,
        }
    if change.is_guest:
        amounts[columns.free_guest_spent_cost] = change.spent
    results: dict[Column[int], ColumnElement[int]] = {
        column: column + amount for column, amount in amounts.items()
    }
    row = update(daily_spending).where(columns.day == change.day)
    exact = row.where(*(result >= 0 for result in results.values())).values(results)
    if (await connection.execute(exact)).rowcount:
        return
    # Sayaç bir yerde eksik kalmış. Üyenin kredisi bu yüzden kesinleşmeden kalmasın. Sayacı
    # düzeltmenin yolu services/billing/README.md'de.
    logger.error("billing.spending_counter_drifted", extra={"day": change.day.isoformat()})
    clamped = {column: func.greatest(0, result) for column, result in results.items()}
    await connection.execute(row.values(clamped))
