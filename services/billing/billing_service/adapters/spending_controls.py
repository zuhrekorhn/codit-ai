"""Günlük sınırların ve bugünün sayacının PostgreSQL'deki hali (ports/spending_controls.py)."""

from datetime import date

from codit_platform.audit import write_audit_log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from billing_service.adapters.daily_spending import read_limits
from billing_service.adapters.tables import audit_logs, daily_spending, spending_limits
from billing_service.domain.daily_spending import (
    DayStatus,
    LimitChange,
    SpendingLimits,
    Usage,
)
from billing_service.domain.manual_credit import Actor


class SqlSpendingControls:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def status(self, day: date) -> DayStatus:
        async with self._engine.connect() as connection:
            return await _status(connection, day, await read_limits(connection))

    async def change_limits(self, actor: Actor, change: LimitChange, day: date) -> DayStatus:
        async with AsyncSession(self._engine) as session, session.begin():
            connection = await session.connection()
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            before = await read_limits(connection, for_update=True)
            limits = change.applied_to(before)
            await connection.execute(update(spending_limits).values(_columns(limits)))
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
            return await _status(connection, day, limits)


def _columns(limits: SpendingLimits) -> dict[str, int]:
    return {
        "total_limit_cost": limits.total,
        "free_limit_cost": limits.free,
        "free_workspace_limit_cost": limits.free_workspace,
        "max_open_answers": limits.max_open_answers,
        "workspace_share_percent": limits.workspace_share_percent,
    }


async def _status(connection: AsyncConnection, day: date, limits: SpendingLimits) -> DayStatus:
    query = select(daily_spending).where(daily_spending.c.day == day)
    row = (await connection.execute(query)).one_or_none()
    if row is None:
        # Günün satırını ilk iş açar.
        return DayStatus(day, limits, total=Usage(0, 0), free=Usage(0, 0), free_guest_spent=0)
    return DayStatus(
        day,
        limits,
        total=Usage(row.total_spent_cost, row.total_reserved_cost),
        free=Usage(row.free_spent_cost, row.free_reserved_cost),
        free_guest_spent=row.free_guest_spent_cost,
    )
