"""Günün harcama sayacı (tbl_daily_spending).

Bütün istekler günün aynı satırını bekler. Bu yüzden sayaç her transaction'ın son adımıdır.
"""

import logging
from datetime import date

from sqlalchemy import Column, ColumnElement, func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from billing_service.adapters.tables import daily_spending
from billing_service.domain.daily_spending import SpendingChange

logger = logging.getLogger(__name__)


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
