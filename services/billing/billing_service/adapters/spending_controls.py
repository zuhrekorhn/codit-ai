"""Günlük sınırların ve bugünün sayacının PostgreSQL'deki hali (ports/spending_controls.py)."""

from datetime import date, datetime
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, func, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from billing_service.adapters.daily_spending import limits_of
from billing_service.adapters.tables import audit_logs, daily_spending, spending_limits
from billing_service.domain.daily_spending import (
    DayStatus,
    LimitChange,
    LimitsChangedError,
    SpendingLimits,
    Usage,
)
from billing_service.domain.manual_credit import Actor


class SqlSpendingControls:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def status(self, day: date) -> DayStatus:
        async with self._engine.connect() as connection:
            # Sınırlar ve değiştikleri an aynı satırdan okunur. Ayrı okunsaydı araya giren bir
            # değişiklik, eski sınırları yeni zamanla gösterirdi.
            row = (await connection.execute(select(spending_limits))).one()
            return await _status(connection, day, row)

    async def change_limits(
        self, actor: Actor, change: LimitChange, *, seen_at: datetime, day: date
    ) -> DayStatus:
        async with AsyncSession(self._engine) as session, session.begin():
            connection = await session.connection()
            # Aynı anda gelen ikinci istek burada bekler ve birincinin yazdığını görür.
            row = (await connection.execute(select(spending_limits).with_for_update())).one()
            before = limits_of(row)
            limits = change.applied_to(before)
            # Cevabı yolda kaybolan istek tekrar gelirse hata almaz.
            if limits == before:
                return await _status(connection, day, row)
            if row.updated_at != seen_at:
                raise LimitsChangedError
            statement = (
                update(spending_limits)
                .values(_columns(limits) | {"updated_at": func.now()})
                .returning(spending_limits)
            )
            changed = (await connection.execute(statement)).one()
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="spending_limits.updated",
                target_type="spending_limits",
                target_id="1",
                before=_columns(before),
                after=_columns(limits),
            )
            return await _status(connection, day, changed)


def _columns(limits: SpendingLimits) -> dict[str, int]:
    return {
        "total_limit_cost": limits.total,
        "free_limit_cost": limits.free,
        "free_workspace_limit_cost": limits.free_workspace,
        "max_open_answers": limits.max_open_answers,
        "workspace_share_percent": limits.workspace_share_percent,
    }


async def _status(connection: AsyncConnection, day: date, limits_row: Row[Any]) -> DayStatus:
    limits, updated_at = limits_of(limits_row), limits_row.updated_at
    query = select(daily_spending).where(daily_spending.c.day == day)
    row = (await connection.execute(query)).one_or_none()
    if row is None:
        # Günün satırını ilk iş açar.
        nothing = Usage(0, 0)
        return DayStatus(day, limits, updated_at, total=nothing, free=nothing, free_guest_spent=0)
    return DayStatus(
        day,
        limits,
        updated_at,
        total=Usage(row.total_spent_cost, row.total_reserved_cost),
        free=Usage(row.free_spent_cost, row.free_reserved_cost),
        free_guest_spent=row.free_guest_spent_cost,
    )
