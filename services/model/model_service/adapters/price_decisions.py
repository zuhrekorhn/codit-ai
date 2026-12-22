"""Yöneticinin fiyat değişikliği kararlarının PostgreSQL'deki hali (ports/price_decisions.py)."""

import uuid
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.managed_prices import insert_price
from model_service.adapters.tables import audit_logs, models, price_changes, price_checks
from model_service.domain.managed_model import Actor, PriceAmounts
from model_service.domain.price_change import (
    PriceChange,
    PriceChangeNotFoundError,
    PriceChangeOutdatedError,
    PriceCheck,
)
from model_service.domain.price_history import start_of

_changes = price_changes.c
_OPEN = ("waiting", "asking")


class SqlPriceDecisions:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def pending(self) -> Sequence[PriceChange]:
        is_unseen = _changes.seen_at.is_(None) & _changes.status.in_(["waiting", "applied"])
        query = (
            select(price_changes, models.c.display_name, models.c.provider)
            .join(models, models.c.id == _changes.model_id)
            .where(or_(_changes.status == "asking", is_unseen))
            .order_by(_changes.first_seen_at.desc(), _changes.id.desc())
        )
        async with AsyncSession(self._engine) as session:
            return [_change(row) for row in await session.execute(query)]

    async def last_check(self) -> PriceCheck | None:
        async with AsyncSession(self._engine) as session:
            check = (await session.execute(select(price_checks))).one_or_none()
            if check is None:
                return None
            query = (
                select(models.c.id, models.c.display_name)
                .where(models.c.id.in_(check.unlisted_model_ids), models.c.status != "inactive")
                .order_by(models.c.display_name)
            )
            unlisted = tuple((row.id, row.display_name) for row in await session.execute(query))
            return PriceCheck(check.checked_at, unlisted)

    async def mark_seen(self, actor: Actor, change_id: uuid.UUID, version: int) -> None:
        async with self._shown(change_id, version) as (session, row):
            if row.seen_at is None:
                await _update(session, row, _seen(actor))

    async def apply(self, actor: Actor, change_id: uuid.UUID, version: int) -> None:
        async with self._shown(change_id, version, _OPEN) as (session, row):
            now = (await session.execute(select(func.now()))).scalar_one()
            amounts = PriceAmounts(**row.new_amounts)
            price = await insert_price(session, actor, row.model_id, amounts, start_of(None, now))
            decision = {"status": "applied", "new_price_id": price.id, "is_confirmed": True}
            await _update(session, row, _decided(actor, row) | decision)

    async def reject(self, actor: Actor, change_id: uuid.UUID, version: int) -> None:
        async with self._shown(change_id, version, _OPEN) as (session, row):
            await _update(session, row, _decided(actor, row) | {"status": "rejected"})
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="model.price_rejected",
                target_type="model",
                target_id=str(row.model_id),
                after=row.new_amounts,
            )

    @asynccontextmanager
    async def _shown(
        self, change_id: uuid.UUID, version: int, statuses: Sequence[str] | None = None
    ) -> AsyncGenerator[tuple[AsyncSession, Row[Any]]]:
        """Satırı kilitler. Yöneticinin gördüğü sürüm değilse hata fırlatır."""
        this = _changes.id == change_id
        async with AsyncSession(self._engine) as session, session.begin():
            # Önce model kilitlenir. Worker da bu sırayla kilitler, birbirlerini kilitlemezler.
            model_id = select(_changes.model_id).where(this).scalar_subquery()
            await session.execute(
                select(models.c.id).where(models.c.id == model_id).with_for_update()
            )
            row = (await session.execute(select(price_changes).where(this))).one_or_none()
            if row is None:
                raise PriceChangeNotFoundError
            if row.version != version or (statuses is not None and row.status not in statuses):
                raise PriceChangeOutdatedError
            yield session, row


async def _update(session: AsyncSession, row: Row[Any], values: dict[str, Any]) -> None:
    await session.execute(update(price_changes).where(_changes.id == row.id).values(values))


def _seen(actor: Actor) -> dict[str, Any]:
    return {"seen_at": func.now(), "seen_by": actor.user_id}


def _decided(actor: Actor, row: Row[Any]) -> dict[str, Any]:
    """Karar veren yönetici değişikliği görmüş de sayılır."""
    decided = {"decided_at": func.now(), "decided_by": actor.user_id, "version": row.version + 1}
    return decided | _seen(actor)


def _change(row: Row[Any]) -> PriceChange:
    second = row.second_amounts
    return PriceChange(
        id=row.id,
        model_id=row.model_id,
        model_name=row.display_name,
        provider=row.provider,
        status=row.status,
        old_amounts=PriceAmounts(**row.old_amounts),
        new_amounts=PriceAmounts(**row.new_amounts),
        second_amounts=None if second is None else PriceAmounts(**second),
        version=row.version,
        first_seen_at=row.first_seen_at,
        decided_at=row.decided_at,
    )
